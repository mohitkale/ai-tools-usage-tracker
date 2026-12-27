from __future__ import annotations

import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from ai_usage_tracker.widget import (
    PROVIDER_ORDER,
    DemoProviderCollector,
    DemoSettingsStore,
    UsageWidget,
    WidgetRuntimeError,
    display_from_snapshot,
    error_display,
    load_tk_modules,
)
from ai_usage_tracker.fixtures import codex_snapshot
from ai_usage_tracker.widget_settings import WidgetSettings


def _contrast(first: str, second: str) -> float:
    def luminance(color: str) -> float:
        channels = [int(color[index : index + 2], 16) / 255 for index in (1, 3, 5)]
        red, green, blue = (
            value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
            for value in channels
        )
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    light, dark = sorted((luminance(first), luminance(second)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


class WidgetWithoutDisplayTests(unittest.TestCase):
    def test_text_contrast_meets_wcag_aa(self) -> None:
        ui = UsageWidget
        pairs = [
            (text, background)
            for text in (ui.TEXT, ui.MUTED, ui.FAINT)
            for background in (ui.BG, ui.CARD, ui.SURFACE)
        ]
        pairs += [("#FFFFFF", ui.ACCENT_BUTTON), ("#FFFFFF", ui.ACCENT_BUTTON_HOVER)]
        widget = UsageWidget.__new__(UsageWidget)
        pairs += [
            widget._status_style(status)
            for status in ("available", "ready", "error", "no_data", "loading")
        ]
        for pair in pairs:
            with self.subTest(pair=pair):
                self.assertGreaterEqual(_contrast(*pair), 4.5)

    def test_every_action_has_a_platform_shortcut(self) -> None:
        for platform, modifier in (("darwin", "Command"), ("linux", "Control")):
            bindings = {}
            calls = []
            widget = UsageWidget.__new__(UsageWidget)
            widget.root = SimpleNamespace(
                bind=lambda sequence, handler, add=None: bindings.update(
                    {sequence: handler}
                )
            )
            for name in ("refresh_all", "open_settings", "toggle_compact_mode", "close"):
                setattr(widget, name, lambda name=name: calls.append(name))
            with patch("ai_usage_tracker.widget.sys.platform", platform):
                widget._bind_shortcuts()
            for key in ("r", "comma", "d", "q"):
                self.assertEqual(bindings[f"<{modifier}-{key}>"](None), "break")
            self.assertEqual(
                calls, ["refresh_all", "open_settings", "toggle_compact_mode", "close"]
            )

    def test_keyboard_move_stops_at_the_screen_edge(self) -> None:
        moves = []
        widget = UsageWidget.__new__(UsageWidget)
        position = {"x": 500, "y": 100}
        widget.root = SimpleNamespace(
            winfo_x=lambda: position["x"],
            winfo_y=lambda: position["y"],
            winfo_width=lambda: 472,
            winfo_height=lambda: 300,
            winfo_screenwidth=lambda: 1000,
            winfo_screenheight=lambda: 800,
            geometry=moves.append,
        )
        widget._move_window(-1, 0)
        widget._move_window(0, 1)
        position["x"] = 520
        widget._move_window(1, 0)
        self.assertEqual(moves, ["+476+100", "+500+124", "+528+100"])


class WidgetOnDisplayTests(unittest.TestCase):
    """Uses real Tk with synthetic data; skipped where there is no display."""

    @classmethod
    def setUpClass(cls) -> None:
        try:
            tk, messagebox, ttk = load_tk_modules()
            root = tk.Tk()
        except WidgetRuntimeError as exc:
            raise unittest.SkipTest(str(exc)) from exc
        except tk.TclError as exc:
            raise unittest.SkipTest("no display is available") from exc
        root.withdraw()
        store = DemoSettingsStore()
        store.settings = WidgetSettings(
            enabled_providers=frozenset(PROVIDER_ORDER), always_on_top=False
        )
        cls.widget = UsageWidget(
            root, tk, ttk, messagebox, store, DemoProviderCollector(), demo_mode=True
        )

    @classmethod
    def tearDownClass(cls) -> None:
        root = cls.widget.root
        for job in root.tk.splitlist(root.tk.call("after", "info")):
            root.after_cancel(job)
        cls.widget.close()

    def setUp(self) -> None:
        root = self.widget.root
        for child in root.winfo_children():
            if child.winfo_class() == "Toplevel":
                child.destroy()
        root.focus_set()
        if self.widget.compact_mode:
            self.widget.toggle_compact_mode()
        self.widget.settings = WidgetSettings(
            enabled_providers=frozenset(PROVIDER_ORDER), always_on_top=False
        )
        for provider_id in PROVIDER_ORDER:
            self.widget.displays[provider_id] = self.widget.collector.collect(
                provider_id
            )
        self.widget._render_cards()
        root.update()

    def _descendants(self, parent):
        for child in parent.winfo_children():
            yield child
            yield from self._descendants(child)

    def assert_nothing_is_cut_off(self, window) -> None:
        # The window manager can apply a new size a moment later.
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            window.update()
            if window.winfo_width() >= window.winfo_reqwidth():
                break
            time.sleep(0.02)
        window.update()
        for item in self._descendants(window):
            if not item.winfo_ismapped():
                continue
            if item.winfo_class() == "Label":
                with self.subTest(text=item.cget("text")):
                    self.assertGreaterEqual(item.winfo_width(), item.winfo_reqwidth())
            elif item.winfo_class() == "Canvas":
                for text in item.find_all():
                    if item.type(text) == "text":
                        left, _, right, _ = item.bbox(text)
                        with self.subTest(text=item.itemcget(text, "text")):
                            self.assertGreaterEqual(left, 0)
                            self.assertLessEqual(right, item.winfo_width())

    def _settings_dialog(self):
        self.widget.open_settings()
        self.widget.root.update()
        return next(
            child
            for child in self.widget.root.winfo_children()
            if child.winfo_class() == "Toplevel"
        )

    def test_text_is_not_cut_off_in_any_view(self) -> None:
        self.assert_nothing_is_cut_off(self.widget.root)
        self.assert_nothing_is_cut_off(self._settings_dialog())

    def test_compact_view_widens_for_the_longest_names(self) -> None:
        # All six providers do not fit on a 1024-pixel screen in one row.
        self.widget.settings = WidgetSettings(
            enabled_providers=frozenset({"antigravity", "cursor", "github_copilot"}),
            always_on_top=False,
        )
        self.widget.toggle_compact_mode()
        self.assert_nothing_is_cut_off(self.widget.root)

    def test_tab_order_matches_the_visible_order(self) -> None:
        ui = self.widget
        order = [ui.compact_button]
        while len(order) < 4:
            order.append(order[-1].tk_focusNext())
        self.assertEqual(
            order,
            [ui.compact_button, ui.settings_button, ui.refresh_button, ui.close_button],
        )

    def test_focus_shows_a_ring_and_names_the_button(self) -> None:
        button = self.widget.settings_button
        button.event_generate("<FocusIn>")
        background = button.find_withtag("button-bg")
        fills = {button.itemcget(item, "fill") for item in background}
        self.assertIn(UsageWidget.FOCUS, fills)
        self.assertIn("Settings", self.widget.footer_text.get())

        button.event_generate("<FocusOut>")
        background = button.find_withtag("button-bg")
        fills = {button.itemcget(item, "fill") for item in background}
        self.assertNotIn(UsageWidget.FOCUS, fills)
        self.assertIn("Synthetic demo", self.widget.footer_text.get())

    def test_focus_survives_a_refresh(self) -> None:
        ui = self.widget
        ui.displays["codex"] = error_display("codex")
        ui._render_cards()
        before = ui._card_buttons[("codex", "error")]
        ui.root.update()
        before.focus_set()
        ui._render_cards()
        ui.root.update()
        after = ui._card_buttons[("codex", "error")]
        self.assertIsNot(before, after)
        self.assertIs(ui.root.focus_lastfor(), after)

        ui.displays["codex"] = display_from_snapshot(codex_snapshot())
        ui._render_cards()
        ui.root.update()
        self.assertIs(ui.root.focus_lastfor(), ui.refresh_button)

    def test_focus_follows_the_view_only_for_keyboard_users(self) -> None:
        ui = self.widget
        ui.toggle_compact_mode()
        ui.root.update()
        self.assertIs(ui.root.focus_lastfor(), ui.root)
        ui.toggle_compact_mode()
        ui.root.update()
        ui.compact_button.focus_set()
        ui.toggle_compact_mode()
        ui.root.update()
        self.assertIs(ui.root.focus_lastfor(), ui.compact_footer_button)

    def test_settings_start_on_the_first_provider_and_close_with_escape(self) -> None:
        dialog = self._settings_dialog()
        first = dialog.focus_lastfor()
        self.assertEqual(first.winfo_class(), "Checkbutton")
        self.assertTrue(dialog.bind("<Escape>"))
        first.focus_force()
        dialog.update()
        if dialog.focus_get() is None:
            self.skipTest("the display does not give windows the keyboard")
        first.event_generate("<Escape>")
        self.widget.root.update()
        self.assertFalse(dialog.winfo_exists())

    def test_settings_fit_a_short_screen(self) -> None:
        with patch("tkinter.Misc.winfo_screenheight", return_value=600):
            dialog = self._settings_dialog()
        self.assertLessEqual(dialog.winfo_reqheight(), 600)


if __name__ == "__main__":
    unittest.main()
