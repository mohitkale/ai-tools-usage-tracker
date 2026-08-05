from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
import time
import tomllib
import unittest
from unittest.mock import patch

from ai_usage_tracker.model import DataSource, ProviderSnapshot, QuotaWindow, SnapshotStatus
from ai_usage_tracker import __version__
from ai_usage_tracker.providers.github_copilot import GitHubCopilotProbeError
from ai_usage_tracker.widget_settings import WidgetSettings
from ai_usage_tracker.widget import (
    PROVIDER_ORDER,
    DemoProviderCollector,
    DemoSettingsStore,
    ProviderCollector,
    ProviderDisplay,
    UsageWidget,
    WindowDisplay,
    disabled_display,
    display_from_snapshot,
    error_display,
    planned_display,
)


class WidgetFormattingTests(unittest.TestCase):
    def test_package_and_project_versions_match(self) -> None:
        project = tomllib.loads(
            (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(__version__, "0.2.0")
        self.assertEqual(project["project"]["version"], __version__)

    def test_header_title_is_consistent_across_display_modes(self) -> None:
        self.assertEqual(UsageWidget.HEADER_TITLE, "AI Usage")

    def test_progress_width_maps_percentage_exactly(self) -> None:
        self.assertEqual(UsageWidget._progress_fill_width(400, 76), 304)
        self.assertEqual(UsageWidget._progress_fill_width(400, -10), 0)
        self.assertEqual(UsageWidget._progress_fill_width(400, 150), 400)

    def test_compact_summary_reports_remaining_percentage(self) -> None:
        display = ProviderDisplay(
            "codex",
            "Codex",
            "available",
            "Live",
            (WindowDisplay("7 day", 76, "76% used", None),),
        )

        self.assertEqual(UsageWidget._compact_summary(display), "24% left")

    def test_reset_information_is_summarized_for_the_heading(self) -> None:
        windows = (
            WindowDisplay("5 hour", 20, "20% used", "Resets Aug 6, 2:00 AM"),
            WindowDisplay("7 day", 40, "40% used", "Resets Aug 8, 6:06 PM"),
        )

        self.assertEqual(
            UsageWidget._reset_heading_text(windows),
            "Resets Aug 6, 2:00 AM · +1",
        )
        self.assertEqual(
            UsageWidget._reset_heading_text((windows[0],)),
            "Resets Aug 6, 2:00 AM",
        )
        self.assertIsNone(
            UsageWidget._reset_heading_text(
                (WindowDisplay("Daily", 10, "10% used", None),)
            )
        )

    def test_compact_window_is_materially_narrower(self) -> None:
        widget = UsageWidget.__new__(UsageWidget)
        widget.compact_mode = False
        widget.settings = SimpleNamespace(
            enabled_providers=frozenset({"cursor", "codex"})
        )
        widget.root = SimpleNamespace(winfo_screenwidth=lambda: 1440)
        self.assertEqual(
            widget._current_window_width(),
            UsageWidget.DETAIL_WINDOW_WIDTH,
        )

        widget.compact_mode = True
        self.assertEqual(
            widget._current_window_width(),
            348,
        )
        self.assertLess(
            widget._current_window_width(),
            UsageWidget.DETAIL_WINDOW_WIDTH - 100,
        )
        self.assertEqual(
            widget._current_min_window_height(),
            UsageWidget.COMPACT_MIN_WINDOW_HEIGHT,
        )
        self.assertLess(UsageWidget.COMPACT_MIN_WINDOW_HEIGHT, 100)

    def test_compact_width_adapts_and_stays_on_screen(self) -> None:
        self.assertEqual(
            UsageWidget._compact_width_for_provider_count(1, 1440),
            UsageWidget.COMPACT_MIN_WINDOW_WIDTH,
        )
        self.assertEqual(
            UsageWidget._compact_width_for_provider_count(6, 640),
            560,
        )
        with self.assertRaises(ValueError):
            UsageWidget._compact_width_for_provider_count(-1, 1440)

    def test_compact_cards_stay_in_one_row(self) -> None:
        self.assertEqual(UsageWidget._compact_grid_position(0), (0, 0))
        self.assertEqual(UsageWidget._compact_grid_position(1), (0, 1))
        self.assertEqual(UsageWidget._compact_grid_position(2), (0, 2))
        self.assertEqual(UsageWidget._compact_grid_position(5), (0, 5))
        with self.assertRaises(ValueError):
            UsageWidget._compact_grid_position(-1)

    def test_main_window_is_frameless_on_every_platform(self) -> None:
        frameless_values = []
        widget = UsageWidget.__new__(UsageWidget)
        widget.compact_mode = False
        widget.settings = SimpleNamespace(always_on_top=True)
        widget.root = SimpleNamespace(
            title=lambda _value: None,
            configure=lambda **_values: None,
            resizable=lambda *_values: None,
            attributes=lambda *_values: None,
            overrideredirect=frameless_values.append,
            geometry=lambda _value: None,
            minsize=lambda *_values: None,
            maxsize=lambda *_values: None,
            winfo_screenheight=lambda: 900,
        )

        widget._configure_window()

        self.assertEqual(frameless_values, [True])

    def test_window_is_frameless_before_it_is_shown(self) -> None:
        events = []
        frameless = False

        def override_redirect(value=None):
            nonlocal frameless
            if value is None:
                return frameless
            frameless = bool(value)
            events.append("frameless")
            return None

        widget = UsageWidget.__new__(UsageWidget)
        widget.closed = False
        widget.settings = SimpleNamespace(always_on_top=True)
        widget.root = SimpleNamespace(
            overrideredirect=override_redirect,
            deiconify=lambda: events.append("show"),
            lift=lambda: events.append("lift"),
            attributes=lambda *_values: events.append("topmost"),
            after_idle=lambda callback: callback(),
            after=lambda _delay, callback: callback(),
        )

        widget._show_frameless_window()

        self.assertEqual(events[:2], ["frameless", "show"])
        self.assertTrue(frameless)

    def test_window_level_restores_saved_always_on_top_preference(self) -> None:
        attributes = []
        lifts = []
        widget = UsageWidget.__new__(UsageWidget)
        widget.closed = False
        widget.settings = SimpleNamespace(always_on_top=True)
        widget.root = SimpleNamespace(
            overrideredirect=lambda: True,
            attributes=lambda *values: attributes.append(values),
            lift=lambda: lifts.append(True),
        )

        widget._enforce_window_state()

        self.assertEqual(attributes, [("-topmost", True)])
        self.assertEqual(lifts, [True])

    def test_window_level_respects_disabled_always_on_top_preference(self) -> None:
        attributes = []
        lifts = []
        widget = UsageWidget.__new__(UsageWidget)
        widget.closed = False
        widget.settings = SimpleNamespace(always_on_top=False)
        widget.root = SimpleNamespace(
            overrideredirect=lambda: True,
            attributes=lambda *values: attributes.append(values),
            lift=lambda: lifts.append(True),
        )

        widget._enforce_window_state()

        self.assertEqual(attributes, [("-topmost", False)])
        self.assertEqual(lifts, [])

    def test_header_drag_repositions_frameless_window(self) -> None:
        geometries = []
        widget = UsageWidget.__new__(UsageWidget)
        widget._drag_offset = None
        widget.root = SimpleNamespace(
            winfo_x=lambda: 100,
            winfo_y=lambda: 200,
            geometry=geometries.append,
        )

        widget._start_window_drag(SimpleNamespace(x_root=115, y_root=225))
        widget._drag_window(SimpleNamespace(x_root=200, y_root=300))
        widget._stop_window_drag(None)

        self.assertEqual(geometries, ["+185+275"])
        self.assertIsNone(widget._drag_offset)

    def test_retry_bypasses_global_cooldown_and_shows_immediate_feedback(self) -> None:
        scheduled = []
        updates = []
        widget = UsageWidget.__new__(UsageWidget)
        widget.closed = False
        widget.settings = SimpleNamespace(enabled_providers={"github_copilot"})
        widget.in_progress = set()
        widget.displays = {"github_copilot": error_display("github_copilot")}
        widget.updated_text = SimpleNamespace(set=updates.append)
        widget.root = SimpleNamespace(
            after=lambda delay, callback: scheduled.append((delay, callback)),
            update_idletasks=lambda: None,
        )

        with patch.object(UsageWidget, "_render_cards") as render:
            widget.retry_provider("github_copilot")

        self.assertEqual(widget.displays["github_copilot"].status, "loading")
        self.assertIn("github_copilot", widget.in_progress)
        self.assertEqual(updates, ["Retrying GitHub Copilot…"])
        self.assertEqual(scheduled[0][0], UsageWidget.RETRY_FEEDBACK_DELAY_MS)
        render.assert_called_once_with()

    def test_only_enabled_providers_are_visible_in_provider_order(self) -> None:
        visible = UsageWidget._visible_provider_ids(
            frozenset({"github_copilot", "cursor", "devin"})
        )

        self.assertEqual(visible, ("cursor", "devin", "github_copilot"))

    def test_manual_refresh_cooldown_avoids_duplicate_collection(self) -> None:
        widget = UsageWidget.__new__(UsageWidget)
        widget.closed = False
        widget.last_refresh_started = time.monotonic()
        widget.settings = SimpleNamespace(enabled_providers={"cursor"})
        widget.in_progress = set()
        widget.displays = {}

        widget.refresh_all()

        self.assertEqual(widget.in_progress, set())

    def test_formats_cursor_money_percentage_and_local_reset(self) -> None:
        snapshot = ProviderSnapshot(
            provider_id="cursor",
            display_name="Cursor",
            status=SnapshotStatus.AVAILABLE,
            source=DataSource.PRIVATE_PROVIDER_API,
            collected_at=datetime.now(UTC),
            windows=(
                QuotaWindow(
                    id="billing_cycle",
                    label="Included usage",
                    unit="currency_cents",
                    used=500,
                    limit=2000,
                    remaining=1500,
                    used_percent=25,
                    resets_at=datetime(2026, 8, 1, tzinfo=UTC),
                ),
            ),
        )

        display = display_from_snapshot(snapshot)

        self.assertEqual(display.status_text, "Live API")
        self.assertEqual(display.windows[0].amount_text, "$5.00 of $20.00")
        self.assertEqual(display.windows[0].used_percent, 25)
        self.assertTrue(display.windows[0].reset_text.startswith("Resets "))

    def test_ignores_provider_message_content(self) -> None:
        display = display_from_snapshot(
            {
                "provider_id": "claude",
                "display_name": "CANARY_SECRET_NAME",
                "status": "error",
                "message": "CANARY_SECRET_MESSAGE",
                "windows": [],
            }
        )
        self.assertEqual(display.display_name, "Claude")
        self.assertEqual(display.status_text, "Unavailable")
        self.assertNotIn("CANARY", repr(display))

    def test_disabled_provider_has_no_access_side_effect(self) -> None:
        display = disabled_display("codex")
        self.assertEqual(display.status, "ready")
        self.assertEqual(display.status_text, "Off")

    def test_all_requested_providers_have_visible_list_entries(self) -> None:
        self.assertEqual(
            set(PROVIDER_ORDER),
            {
                "claude",
                "codex",
                "cursor",
                "github_copilot",
                "devin",
                "antigravity",
            },
        )
        self.assertEqual(PROVIDER_ORDER[-1], "github_copilot")
        self.assertEqual(disabled_display("github_copilot").status_text, "Off")


class WidgetCollectorTests(unittest.TestCase):
    def test_demo_collector_uses_only_synthetic_snapshots(self) -> None:
        with (
            patch("ai_usage_tracker.widget.read_cursor_usage") as cursor,
            patch("ai_usage_tracker.widget.read_rate_limits") as codex,
            patch("ai_usage_tracker.widget.read_copilot_cli_usage") as copilot,
            patch("ai_usage_tracker.widget.read_devin_usage") as devin,
            patch("ai_usage_tracker.widget.read_antigravity_usage") as antigravity,
        ):
            collector = DemoProviderCollector()
            displays = tuple(
                collector.collect(provider_id) for provider_id in PROVIDER_ORDER
            )

        self.assertTrue(all(display.status == "available" for display in displays))
        for provider_call in (cursor, codex, copilot, devin, antigravity):
            provider_call.assert_not_called()

    def test_demo_settings_are_in_memory_and_enable_primary_providers(self) -> None:
        store = DemoSettingsStore()

        self.assertEqual(
            store.load().enabled_providers,
            frozenset({"cursor", "claude", "codex"}),
        )
        updated = WidgetSettings(
            enabled_providers=frozenset(PROVIDER_ORDER),
            always_on_top=False,
        )
        store.save(updated)

        self.assertEqual(store.load(), updated)

    def test_known_github_failure_returns_static_safe_guidance(self) -> None:
        with patch(
            "ai_usage_tracker.widget.read_copilot_cli_usage",
            side_effect=GitHubCopilotProbeError(
                "Copilot CLI local usage could not be read safely"
            ),
        ):
            display = ProviderCollector().collect("github_copilot")

        self.assertEqual(display.status, "error")
        self.assertEqual(display.status_text, "Local data unavailable")
        self.assertEqual(
            display.detail,
            "The Copilot CLI usage database could not be opened read-only.",
        )

    def test_unexpected_github_failure_does_not_reach_the_ui(self) -> None:
        with patch(
            "ai_usage_tracker.widget.read_copilot_cli_usage",
            side_effect=RuntimeError("CANARY_SECRET provider output"),
        ):
            display = ProviderCollector().collect("github_copilot")

        self.assertNotIn("CANARY", repr(display))

    def test_missing_claude_snapshot_is_nonfatal(self) -> None:
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "ai_usage_tracker.widget.claude_status_line_state",
                return_value="absent",
            ):
                display = ProviderCollector(Path(directory)).collect("claude")
        self.assertEqual(display.status, "no_data")
        self.assertEqual(display.status_text, "Code setup required")


if __name__ == "__main__":
    unittest.main()
