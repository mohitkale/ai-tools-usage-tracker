"""Contract that every provider adapter must meet."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ai_usage_tracker import widget
from ai_usage_tracker.adapters import ADAPTERS, PUSH_PROVIDERS, ProviderAdapter, SafeError
from ai_usage_tracker.fixtures import all_snapshots, codex_snapshot
from ai_usage_tracker.manifest import load_manifest
from ai_usage_tracker.model import ProviderSnapshot, SnapshotStatus
from ai_usage_tracker.widget import ProviderCollector
from ai_usage_tracker.widget_settings import SUPPORTED_PROVIDERS


class AdapterContractTests(unittest.TestCase):
    def test_every_provider_is_registered_everywhere(self) -> None:
        self.assertEqual(set(ADAPTERS) | PUSH_PROVIDERS, SUPPORTED_PROVIDERS)
        self.assertFalse(set(ADAPTERS) & PUSH_PROVIDERS)
        self.assertLessEqual(
            SUPPORTED_PROVIDERS, {provider.id for provider in load_manifest()}
        )
        self.assertEqual(
            SUPPORTED_PROVIDERS, {snapshot.provider_id for snapshot in all_snapshots()}
        )
        for table in (
            widget.PROVIDER_ORDER,
            widget.PROVIDER_NAMES,
            widget.PROVIDER_DESCRIPTIONS,
            widget.PROVIDER_SUMMARIES,
            widget.PROVIDER_COLORS,
            widget.PROVIDER_MARKS,
        ):
            self.assertEqual(SUPPORTED_PROVIDERS, set(table))

    def test_missing_provider_gives_no_usage_and_no_private_text(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / "CANARY_SECRET_HOME"
            environment = {
                name: str(home)
                for name in (
                    "HOME",
                    "USERPROFILE",
                    "APPDATA",
                    "LOCALAPPDATA",
                    "XDG_CONFIG_HOME",
                    "PATH",
                )
            }
            with (
                patch.dict(os.environ, environment, clear=True),
                # Codex also looks in a fixed application folder.
                patch(
                    "ai_usage_tracker.providers.codex._automatic_codex_candidates",
                    return_value=(),
                ),
            ):
                for provider_id, adapter in ADAPTERS.items():
                    with self.subTest(provider=provider_id):
                        try:
                            snapshot = adapter.read()
                        except Exception as exc:
                            self.assertNotIn("CANARY", str(exc))
                        else:
                            self.assertIsInstance(snapshot, ProviderSnapshot)
                            self.assertEqual(snapshot.provider_id, provider_id)
                            self.assertNotEqual(
                                snapshot.status, SnapshotStatus.AVAILABLE
                            )

    def _collect(self, adapter: ProviderAdapter) -> widget.ProviderDisplay:
        with patch.dict(ADAPTERS, {adapter.id: adapter}):
            return ProviderCollector().collect(adapter.id)

    def test_exceptions_never_reach_the_display(self) -> None:
        def fail() -> ProviderSnapshot:
            raise RuntimeError("CANARY_SECRET /private/path")

        for provider_id, adapter in ADAPTERS.items():
            with self.subTest(provider=provider_id):
                display = self._collect(
                    ProviderAdapter(provider_id, fail, adapter.explain)
                )
                self.assertEqual(display.status, "error")
                self.assertNotIn("CANARY", repr(display))

        display = self._collect(
            ProviderAdapter("codex", fail, lambda _error: SafeError("Setup", "Do this."))
        )
        self.assertEqual((display.status_text, display.detail), ("Setup", "Do this."))

    def test_adapter_cannot_report_for_another_provider(self) -> None:
        self.assertEqual(
            self._collect(ProviderAdapter("devin", codex_snapshot)).status, "error"
        )


if __name__ == "__main__":
    unittest.main()
