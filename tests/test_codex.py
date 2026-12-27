from __future__ import annotations

from datetime import UTC, datetime
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

from ai_usage_tracker.model import DataSource, SnapshotStatus
from ai_usage_tracker.providers.codex import (
    CodexProbeError,
    _minimal_environment,
    parse_rate_limits_result,
    resolve_codex_executable,
)


class CodexRateLimitParserTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 7, 22, tzinfo=UTC)

    def test_normalizes_windows_and_discards_account_metadata(self) -> None:
        result = {
            "rateLimits": {
                "limitId": "codex",
                "primary": {
                    "usedPercent": 17,
                    "windowDurationMins": 10080,
                    "resetsAt": 1785110400,
                },
                "secondary": {
                    "usedPercent": 22,
                    "windowDurationMins": 300,
                    "resetsAt": 1784689200,
                },
                "planType": "CANARY_SECRET_PLAN",
                "credits": {"balance": "CANARY_SECRET_BALANCE"},
            },
            "rateLimitResetCredits": {
                "availableCount": 1,
                "credits": [{"id": "CANARY_SECRET_CREDIT_ID"}],
            },
        }

        snapshot = parse_rate_limits_result(result, collected_at=self.now)

        self.assertEqual(snapshot.status, SnapshotStatus.AVAILABLE)
        self.assertEqual(snapshot.source, DataSource.OFFICIAL_LOCAL_PROCESS)
        self.assertEqual([window.label for window in snapshot.windows], ["7 day", "5 hour"])
        self.assertEqual(snapshot.windows[0].used_percent, 17)
        serialized = json.dumps(snapshot.to_dict())
        self.assertNotIn("CANARY_SECRET", serialized)
        self.assertNotIn("planType", serialized)
        self.assertNotIn("rateLimitResetCredits", serialized)

    def test_missing_snapshot_returns_no_data(self) -> None:
        snapshot = parse_rate_limits_result({}, collected_at=self.now)
        self.assertEqual(snapshot.status, SnapshotStatus.NO_DATA)

    def test_labels_longer_windows_in_whole_units(self) -> None:
        for minutes, label in (
            (300, "5 hour"),
            (1440, "24 hour"),
            (43200, "30 day"),
            (120, "2 hour"),
            (90, "90 minute"),
        ):
            snapshot = parse_rate_limits_result(
                {
                    "rateLimits": {
                        "primary": {"usedPercent": 1, "windowDurationMins": minutes}
                    }
                }
            )
            with self.subTest(minutes=minutes):
                self.assertEqual(snapshot.windows[0].label, label)

    @staticmethod
    def _spend(**limit: object):
        return parse_rate_limits_result(
            {
                "rateLimits": {
                    "primary": None,
                    "secondary": None,
                    "individualLimit": {
                        "used": "12.50",
                        "limit": "50",
                        "remainingPercent": 75,
                        "resetsAt": 1785110400,
                        **limit,
                    },
                }
            }
        ).windows[0]

    def test_reads_spend_limit_when_there_are_no_rolling_windows(self) -> None:
        dollars = self._spend(unit="usd")
        self.assertEqual((dollars.used, dollars.limit), (1250, 5000))
        self.assertEqual(dollars.unit, "currency_cents")
        self.assertEqual(dollars.used_percent, 25)

        credits = self._spend()
        self.assertEqual((credits.used, credits.limit), (12.5, 50))
        self.assertEqual(credits.unit, "credits")

    def test_uncapped_spend_has_no_percentage(self) -> None:
        window = self._spend(unit="usd", limit="unlimited", remainingPercent=100)
        self.assertEqual(window.label, "Spend")
        self.assertIsNone(window.limit)
        self.assertIsNone(window.used_percent)

    def test_malformed_spend_limit_fails_closed(self) -> None:
        for limit in (
            {"unit": "CANARY"},
            {"used": 12},
            {"used": "nan"},
            {"used": "1e9"},
            {"limit": None},
            {"remainingPercent": 101},
        ):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                self._spend(**limit)

    def test_rejects_invalid_window_duration(self) -> None:
        with self.assertRaisesRegex(ValueError, "positive"):
            parse_rate_limits_result(
                {
                    "rateLimits": {
                        "primary": {
                            "usedPercent": 1,
                            "windowDurationMins": 0,
                        }
                    }
                },
                collected_at=self.now,
            )

    def test_child_environment_excludes_authentication_variables(self) -> None:
        with patch.dict(
            os.environ,
            {
                "HOME": "/safe/home",
                "PATH": "/safe/bin",
                "CODEX_ACCESS_TOKEN": "CANARY_SECRET_CODEX_ACCESS",
                "OPENAI_API_KEY": "CANARY_SECRET_OPENAI_KEY",
            },
            clear=True,
        ):
            environment = _minimal_environment()

        self.assertEqual(environment["HOME"], "/safe/home")
        self.assertNotIn("CODEX_ACCESS_TOKEN", environment)
        self.assertNotIn("OPENAI_API_KEY", environment)
        self.assertNotIn("CANARY_SECRET", json.dumps(environment))

    def test_resolves_codex_from_configured_install_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            install_dir = Path(directory)
            executable = install_dir / ("codex.exe" if os.name == "nt" else "codex")
            executable.write_bytes(b"test executable")
            if os.name != "nt":
                executable.chmod(executable.stat().st_mode | stat.S_IXUSR)
            with (
                patch.dict(os.environ, {"CODEX_INSTALL_DIR": str(install_dir)}, clear=False),
                patch("ai_usage_tracker.providers.codex.shutil.which", return_value=None),
            ):
                resolved = resolve_codex_executable()

            self.assertEqual(resolved, executable.resolve())

    def test_explicit_non_executable_path_fails_without_disclosing_it(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            candidate = Path(directory) / "private-codex-path"
            candidate.write_text("not executable", encoding="utf-8")
            if os.name == "nt":
                candidate.unlink()

            with self.assertRaises(CodexProbeError) as caught:
                resolve_codex_executable(str(candidate))

            self.assertNotIn(str(candidate), str(caught.exception))


if __name__ == "__main__":
    unittest.main()
