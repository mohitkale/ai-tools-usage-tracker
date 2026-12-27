from __future__ import annotations

from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from ai_usage_tracker import diagnostics
from ai_usage_tracker.cli import main
from ai_usage_tracker.widget import UsageWidget, error_display
from ai_usage_tracker.widget_settings import (
    SUPPORTED_PROVIDERS,
    WidgetSettings,
    WidgetSettingsStore,
)


USERNAME = "canaryuser"
HOSTNAME = "canary-host"
EMAIL = "canary.person@example.invalid"
TOKEN = "CANARY_SECRET_TOKEN"
CANARIES = (USERNAME, HOSTNAME, EMAIL, TOKEN, "canary", "/", "\\", "@")

FIXED_WORDS = (
    set(diagnostics.OPERATING_SYSTEMS.values())
    | set(diagnostics.ARCHITECTURES.values())
    | diagnostics.SETTINGS_STATES
    | diagnostics.SETUP_STATES
    | diagnostics.RESULT_STATES
    | SUPPORTED_PROVIDERS
    | {diagnostics.UNKNOWN, "packaged", "source"}
)
ALL_ENABLED = WidgetSettings(enabled_providers=SUPPORTED_PROVIDERS)


def _strings(value: object):
    if isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, str):
        yield value


class DiagnosticsPrivacyTests(unittest.TestCase):
    """Plants private values everywhere the report looks, then searches for them."""

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name) / USERNAME
        self.data = self.home / "data"
        environment = {
            "HOME": str(self.home),
            "USERPROFILE": str(self.home),
            "APPDATA": str(self.home / "AppData"),
            "LOCALAPPDATA": str(self.home / "LocalAppData"),
            "XDG_CONFIG_HOME": str(self.home / ".config"),
            "CODEX_HOME": str(self.home / TOKEN),
            "CODEX_INSTALL_DIR": str(self.home / "codex"),
            "COPILOT_HOME": str(self.home / ".copilot"),
            "PATH": str(self.home / "bin"),
            "USER": USERNAME,
            "LOGNAME": USERNAME,
            "USERNAME": USERNAME,
            "OPENAI_API_KEY": TOKEN,
        }
        for patcher in (
            patch.dict(os.environ, environment, clear=True),
            patch("platform.node", return_value=HOSTNAME),
            patch("platform.release", return_value=f"6.8.0-{USERNAME}@{HOSTNAME}"),
            patch("platform.version", return_value=f"10.0.26100 {EMAIL}"),
            patch("platform.mac_ver", return_value=(f"26.6 {TOKEN}", ("", "", ""), "")),
            patch("platform.machine", return_value=HOSTNAME),
            patch("platform.python_version", return_value=f"3.11.9+{USERNAME}"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

        for path in (
            diagnostics.default_cursor_database(),
            diagnostics.default_devin_database(),
            diagnostics.default_copilot_cli_database(),
        ):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"{TOKEN} {EMAIL}", encoding="utf-8")
        claude = self.home / ".claude" / "settings.json"
        claude.parent.mkdir(parents=True)
        claude.write_text(
            json.dumps(
                {
                    "statusLine": {"type": "command", "command": f"{TOKEN} {EMAIL}"},
                    "env": {"ANTHROPIC_API_KEY": TOKEN},
                }
            ),
            encoding="utf-8",
        )

    def assert_private(self, text: str) -> None:
        for canary in CANARIES:
            self.assertNotIn(canary.casefold(), text.casefold())
        self.assertNotIn(str(Path.home()).casefold(), text.casefold())
        for value in _strings(json.loads(text)):
            if value not in FIXED_WORDS:
                self.assertRegex(value, r"\A[0-9]{1,5}(\.[0-9]{1,5}){0,3}\Z")

    def test_report_has_no_tokens_emails_usernames_or_paths(self) -> None:
        document = diagnostics.build_diagnostics(ALL_ENABLED, tk_version=f"9.0 {TOKEN}")
        self.assert_private(json.dumps(document))

        providers = {item["id"]: item for item in document["providers"]}
        self.assertEqual(providers["cursor"]["setup"], "found")
        self.assertEqual(providers["devin"]["setup"], "found")
        self.assertEqual(providers["github_copilot"]["setup"], "found")
        self.assertEqual(providers["claude"]["setup"], "status_line_different")
        self.assertTrue(providers["codex"]["custom_location"])
        self.assertEqual(document["python_version"], "3.11.9")
        self.assertEqual(document["tk_version"], "9.0")
        self.assertEqual(document["architecture"], "unknown")

    def test_unexpected_values_and_failures_are_not_repeated(self) -> None:
        def fail() -> str:
            raise RuntimeError(f"{self.home} {TOKEN} {EMAIL}")

        with patch.dict(
            diagnostics._SETUP_CHECKS, {"cursor": fail, "devin": lambda: EMAIL}
        ):
            document = diagnostics.build_diagnostics(
                ALL_ENABLED,
                settings_state=TOKEN,
                results={provider: EMAIL for provider in SUPPORTED_PROVIDERS},
            )
        self.assert_private(json.dumps(document))
        providers = {item["id"]: item for item in document["providers"]}
        self.assertEqual(providers["cursor"]["setup"], "unreadable")
        self.assertEqual(providers["devin"]["setup"], "unknown")

    def test_command_line_report_is_private(self) -> None:
        store = WidgetSettingsStore(self.data)
        store.save(ALL_ENABLED)
        for prepare, state in (
            (lambda: None, "loaded"),
            (lambda: store.path.write_text(f"{TOKEN} {EMAIL}"), "unreadable"),
        ):
            prepare()
            output = StringIO()
            with redirect_stdout(output):
                exit_code = main(["diagnostics", "--data-dir", str(self.data)])
            self.assertEqual(exit_code, 0)
            self.assertEqual(json.loads(output.getvalue())["settings"], state)
            self.assert_private(output.getvalue())

    def test_widget_report_drops_provider_text(self) -> None:
        widget = UsageWidget.__new__(UsageWidget)
        widget.settings = ALL_ENABLED
        widget.settings_state = "loaded"
        widget.demo_mode = False
        widget.tk = SimpleNamespace(TkVersion=9.0)
        widget.displays = {
            provider: error_display(provider, f"{TOKEN} {EMAIL}", USERNAME)
            for provider in SUPPORTED_PROVIDERS
        }
        text = widget.diagnostics_text()
        self.assert_private(text)
        self.assertEqual(
            {item["last_result"] for item in json.loads(text)["providers"]}, {"error"}
        )


class DiagnosticsAccessTests(unittest.TestCase):
    def test_providers_that_are_off_are_not_looked_at(self) -> None:
        checks = {
            provider: lambda: self.fail("an unapproved provider was checked")
            for provider in diagnostics._SETUP_CHECKS
        }
        with patch.dict(diagnostics._SETUP_CHECKS, checks):
            document = diagnostics.build_diagnostics(WidgetSettings())
            diagnostics.build_diagnostics(ALL_ENABLED, check_setup=False)
        for provider in document["providers"]:
            self.assertEqual(set(provider), {"id", "enabled"})

    def test_file_states(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "file").touch()
            self.assertEqual(diagnostics._file_state(root / "file"), "found")
            self.assertEqual(diagnostics._file_state(root), "not_a_file")
            self.assertEqual(diagnostics._file_state(root / "none"), "missing")
            self.assertEqual(diagnostics._file_state(root / "file" / "x"), "missing")
            if os.name != "nt":
                (root / "link").symlink_to(root / "file")
                self.assertEqual(diagnostics._file_state(root / "link"), "symlink")

    def test_version_is_a_plain_number(self) -> None:
        self.assertTrue(
            re.fullmatch(r"[0-9.]+", diagnostics.build_diagnostics(WidgetSettings())["app_version"])
        )


if __name__ == "__main__":
    unittest.main()
