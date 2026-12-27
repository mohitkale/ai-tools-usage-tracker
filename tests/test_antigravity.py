from __future__ import annotations

from datetime import UTC, datetime
import json
import os
from pathlib import Path
import sys
import tempfile
import textwrap
import time
import unittest
from unittest.mock import patch

from ai_usage_tracker.model import DataSource, SnapshotStatus
from ai_usage_tracker.providers.antigravity import (
    AntigravityProbeError,
    _minimal_environment,
    _parse_version,
    parse_usage_report,
    read_antigravity_usage,
    resolve_agy_executable,
)
from ai_usage_tracker.widget import PROVIDER_ERROR_HINTS, ProviderCollector


NOW = datetime(2026, 12, 27, tzinfo=UTC)


def _report(*groups: object, status: str = "SUCCESS") -> bytes:
    return json.dumps(
        {
            "conversation_id": "CANARY_SECRET_CONVERSATION",
            "status": status,
            "response": "CANARY_SECRET_RESPONSE",
            "command": {
                "name": "usage",
                "data": {
                    "description": "CANARY_SECRET_DESCRIPTION",
                    "groups": list(groups),
                },
            },
        }
    ).encode()


def _group(name: str, *buckets: dict[str, object]) -> dict[str, object]:
    return {"name": name, "description": "CANARY_SECRET_GROUP", "buckets": list(buckets)}


GEMINI = _group(
    "CANARY_SECRET_GEMINI_NAME",
    {
        "id": "gemini-weekly",
        "name": "CANARY_SECRET_BUCKET",
        "window": "weekly",
        "remaining_fraction": 0.75,
        "reset_time": "2027-01-01T00:00:00Z",
    },
    {
        "id": "gemini-5h",
        "window": "5h",
        "remaining_fraction": 0.5,
        "reset_time": "2026-12-27T05:00:00Z",
    },
)


class AntigravityReportTests(unittest.TestCase):
    def test_normalizes_limits_and_drops_every_provider_string(self) -> None:
        snapshot = parse_usage_report(
            _report(
                GEMINI,
                _group("x", {"id": "3p-5h", "window": "5h", "remaining_fraction": 1}),
                _group(
                    "y",
                    {
                        "id": "CANARY_SECRET_ID",
                        "window": "weekly",
                        "remaining_fraction": 0.1,
                    },
                ),
            ),
            collected_at=NOW,
        )

        self.assertEqual(snapshot.source, DataSource.OFFICIAL_LOCAL_PROCESS)
        self.assertEqual(
            [(w.label, w.used_percent) for w in snapshot.windows],
            [
                ("Gemini 5 hour", 50),
                ("Claude/GPT 5 hour", 0),
                ("Gemini weekly", 25),
                ("Other weekly", 90),
            ],
        )
        self.assertEqual(
            snapshot.windows[0].resets_at, datetime(2026, 12, 27, 5, tzinfo=UTC)
        )
        self.assertNotIn("CANARY", json.dumps(snapshot.to_dict()))

    def test_disabled_and_missing_limits_are_not_reported_as_available(self) -> None:
        snapshot = parse_usage_report(
            _report(
                _group(
                    "x",
                    {
                        "id": "gemini-5h",
                        "window": "5h",
                        "remaining_fraction": 1,
                        "disabled": True,
                    },
                    {"id": "3p-5h", "window": "5h"},
                    {"id": ["3p-5h"], "window": {"x": 1}},
                )
            ),
            collected_at=NOW,
        )
        self.assertEqual(snapshot.status, SnapshotStatus.NO_DATA)

    def test_counts_and_unscheduled_resets(self) -> None:
        snapshot = parse_usage_report(
            _report(
                _group(
                    "x",
                    {
                        "id": "gemini-weekly",
                        "window": "weekly",
                        "remaining_amount": 12,
                        "reset_time": "0001-01-01T00:00:00Z",
                    },
                )
            ),
            collected_at=NOW,
        )
        self.assertEqual(snapshot.windows[0].remaining, 12)
        self.assertIsNone(snapshot.windows[0].used_percent)
        self.assertIsNone(snapshot.windows[0].resets_at)

    def test_repeated_limits_get_unique_identifiers(self) -> None:
        bucket = {"id": "new-model", "window": "weekly", "remaining_fraction": 0.5}
        snapshot = parse_usage_report(
            _report(_group("x", bucket, bucket)), collected_at=NOW
        )
        self.assertEqual(
            [window.id for window in snapshot.windows], ["other_weekly", "other_weekly_2"]
        )

    def test_unsupported_reports_fail_closed(self) -> None:
        limit = {"id": "gemini-5h", "window": "5h"}
        for payload in (
            b"not json",
            b"[]",
            b'{"status": "SUCCESS"}',
            _report(GEMINI, status="ERROR"),
            _report(_group("x", {**limit, "remaining_fraction": True})),
            _report(_group("x", {**limit, "remaining_fraction": [1]})),
            _report(_group("x", {**limit, "remaining_fraction": "0.5"})),
            _report(_group("x", {**limit, "remaining_fraction": -1})),
            _report(_group("x", {**limit, "remaining_fraction": float("nan")})),
            _report(
                _group("x", {**limit, "remaining_fraction": 1, "reset_time": "soon"})
            ),
            _report(*[GEMINI] * 17),
        ):
            with self.subTest(payload=payload[:60]), self.assertRaises(ValueError):
                parse_usage_report(payload)

    def test_malformed_identifiers_fall_back_to_a_static_label(self) -> None:
        snapshot = parse_usage_report(
            _report(
                _group("x", {"id": ["3p-5h"], "window": {}, "remaining_fraction": 1})
            ),
            collected_at=NOW,
        )
        self.assertEqual(snapshot.windows[0].label, "Other quota")

    def test_parses_plain_versions_only(self) -> None:
        self.assertEqual(_parse_version(b"1.5.28\n"), (1, 5, 28))
        self.assertIsNone(_parse_version(b"agy 1.5"))


class AntigravityProcessTests(unittest.TestCase):
    def test_child_environment_excludes_credentials(self) -> None:
        with patch.dict(
            os.environ,
            {
                "HOME": "/safe/home",
                "GEMINI_API_KEY": "CANARY_SECRET_GEMINI",
                "GOOGLE_API_KEY": "CANARY_SECRET_GOOGLE",
            },
            clear=True,
        ):
            environment = _minimal_environment()
        self.assertEqual(environment["HOME"], "/safe/home")
        self.assertEqual(environment["AGY_CLI_DISABLE_AUTO_UPDATE"], "true")
        self.assertNotIn("CANARY", json.dumps(environment))

    def test_missing_cli_gives_static_guidance(self) -> None:
        with (
            tempfile.TemporaryDirectory() as directory,
            patch(
                "ai_usage_tracker.widget.read_antigravity_usage",
                side_effect=AntigravityProbeError("CANARY_SECRET_DETAIL"),
            ),
        ):
            display = ProviderCollector(Path(directory)).collect("antigravity")
        self.assertEqual(display.status, "error")
        self.assertNotIn("CANARY", repr(display))
        self.assertIn("agy", PROVIDER_ERROR_HINTS["antigravity"])


@unittest.skipIf(os.name == "nt", "the fake CLI is a POSIX script")
class AntigravityFakeCliTests(unittest.TestCase):
    """Runs a synthetic executable; the real CLI is never started."""

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.calls = self.root / "calls"

    def _cli(
        self, *, version: str = "1.6.4", signed_in: bool = True, usage: str = ""
    ) -> Path:
        path = self.root / "agy"
        body = usage or f"sys.stdout.write({_report(GEMINI).decode()!r})"
        path.write_text(
            f"#!{sys.executable} -I\n"
            + textwrap.dedent(
                f"""\
                import sys, time
                args = sys.argv[1:]
                with open({str(self.calls)!r}, "a") as calls:
                    calls.write(" ".join(args) + "\\n")
                print("CANARY_SECRET_ACCOUNT", file=sys.stderr)
                if args == ["--version"]:
                    print({version!r})
                elif args == ["login", "--status"]:
                    sys.exit({0 if signed_in else 1})
                else:
                """
            )
            + textwrap.indent(body, "    ")
            + "\n",
            encoding="utf-8",
        )
        path.chmod(0o700)
        return path

    def _arguments(self) -> list[str]:
        return self.calls.read_text().splitlines()

    def test_reads_usage_with_fixed_arguments(self) -> None:
        snapshot = read_antigravity_usage(self._cli())
        self.assertEqual(snapshot.status, SnapshotStatus.AVAILABLE)
        self.assertEqual(
            self._arguments(),
            [
                "--version",
                "login --status",
                f"--log-file {os.devnull} usage --json",
            ],
        )

    def test_old_cli_is_refused_before_anything_else_runs(self) -> None:
        with self.assertRaisesRegex(AntigravityProbeError, "1.5.28"):
            read_antigravity_usage(self._cli(version="1.5.27"))
        self.assertEqual(self._arguments(), ["--version"])

    def test_signed_out_cli_is_never_asked_for_usage(self) -> None:
        with self.assertRaisesRegex(AntigravityProbeError, "not signed in"):
            read_antigravity_usage(self._cli(signed_in=False))
        self.assertEqual(len(self._arguments()), 2)

    def test_failure_oversize_and_hang_are_static_errors(self) -> None:
        for usage, message in (
            ("sys.exit(1)", "could not report"),
            ("print('{}')", "unsupported"),
            ("sys.stdout.write('x' * (1024 * 1024 + 1))", "size limit"),
        ):
            with (
                self.subTest(usage=usage),
                self.assertRaisesRegex(AntigravityProbeError, message),
            ):
                read_antigravity_usage(self._cli(usage=usage))

        started = time.monotonic()
        with self.assertRaisesRegex(AntigravityProbeError, "timed out"):
            read_antigravity_usage(
                self._cli(usage="time.sleep(60)"), timeout_seconds=2
            )
        self.assertLess(time.monotonic() - started, 10)

    def test_resolves_installer_target_without_path(self) -> None:
        target = self.root / ".local" / "bin" / "agy"
        target.parent.mkdir(parents=True)
        self._cli().rename(target)
        with (
            patch.object(Path, "home", return_value=self.root),
            patch(
                "ai_usage_tracker.providers.antigravity.shutil.which",
                return_value=None,
            ),
        ):
            self.assertEqual(resolve_agy_executable(), target)


if __name__ == "__main__":
    unittest.main()
