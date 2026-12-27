"""Setup diagnostics that are safe to paste into a public issue.

Nothing is redacted after the fact. Every value is a constant from this file, a
plain version number, a boolean, or a setting from a fixed list, so a path,
username, hostname, email address, or token has no way into the report.
"""

from __future__ import annotations

import os
from pathlib import Path
import platform
import re
import stat
import sys
from typing import Any, Callable, Mapping

from . import __version__
from .providers.claude_setup import (
    ClaudeSetupError,
    claude_status_line_state,
    widget_capture_argv,
)
from .providers.codex import CodexProbeError, resolve_codex_executable
from .providers.cursor import default_cursor_database
from .providers.devin import default_devin_database
from .providers.github_copilot import default_copilot_cli_database
from .widget_settings import SUPPORTED_PROVIDERS, WidgetSettings, WidgetSettingsStore


UNKNOWN = "unknown"
OPERATING_SYSTEMS = {"darwin": "macOS", "win32": "Windows", "linux": "Linux"}
ARCHITECTURES = {
    "aarch64": "arm64",
    "amd64": "x86_64",
    "arm64": "arm64",
    "x86_64": "x86_64",
}
SETTINGS_STATES = frozenset({"loaded", "unreadable", "demo"})
SETUP_STATES = frozenset(
    {
        "found",
        "missing",
        "symlink",
        "not_a_file",
        "unreadable",
        "status_line_absent",
        "status_line_installed",
        "status_line_different",
        "not_checked",
    }
)
RESULT_STATES = frozenset(
    {"available", "no_data", "error", "unavailable", "loading", "not_run"}
)
_VERSION_PREFIX = re.compile(r"[0-9]{1,5}(?:\.[0-9]{1,5}){0,3}")


def _allowed(value: Any, allowed: frozenset[str]) -> str:
    return value if isinstance(value, str) and value in allowed else UNKNOWN


def _version(value: Any) -> str:
    """Keep only leading numbers; build suffixes can name a machine or a user."""
    match = _VERSION_PREFIX.match(value) if isinstance(value, str) else None
    return match.group() if match else UNKNOWN


def _os_version() -> str:
    if sys.platform == "darwin":
        return _version(platform.mac_ver()[0])
    if sys.platform == "win32":
        return _version(platform.version())
    return _version(platform.release())


def _file_state(path: Path) -> str:
    """Look at file metadata only; the file is never opened."""
    try:
        mode = path.lstat().st_mode
    except (FileNotFoundError, NotADirectoryError):
        return "missing"
    except OSError:
        return "unreadable"
    if stat.S_ISLNK(mode):
        return "symlink"
    return "found" if stat.S_ISREG(mode) else "not_a_file"


def _codex_state() -> str:
    try:
        resolve_codex_executable()
    except CodexProbeError:
        return "missing"
    return "found"


def _claude_state() -> str:
    try:
        return f"status_line_{claude_status_line_state(widget_capture_argv())}"
    except (ClaudeSetupError, OSError, ValueError):
        return "unreadable"


# Antigravity is absent because its data source is changing.
_SETUP_CHECKS: Mapping[str, Callable[[], str]] = {
    "claude": _claude_state,
    "codex": _codex_state,
    "cursor": lambda: _file_state(default_cursor_database()),
    "devin": lambda: _file_state(default_devin_database()),
    "github_copilot": lambda: _file_state(default_copilot_cli_database()),
}
_LOCATION_OVERRIDES = {"codex": "CODEX_HOME", "github_copilot": "COPILOT_HOME"}


def _setup_state(provider_id: str) -> str:
    check = _SETUP_CHECKS.get(provider_id)
    if check is None:
        return "not_checked"
    try:
        return _allowed(check(), SETUP_STATES)
    except Exception:
        # An unexpected failure can carry a path, so only its category is kept.
        return "unreadable"


def build_diagnostics(
    settings: WidgetSettings,
    *,
    settings_state: str = "loaded",
    results: Mapping[str, str] | None = None,
    tk_version: str | None = None,
    check_setup: bool = True,
) -> dict[str, Any]:
    """Describe the setup. Providers that are off are not looked at."""
    providers = []
    for provider_id in sorted(SUPPORTED_PROVIDERS):
        enabled = provider_id in settings.enabled_providers
        provider: dict[str, Any] = {"id": provider_id, "enabled": enabled}
        if enabled:
            provider["setup"] = (
                _setup_state(provider_id) if check_setup else "not_checked"
            )
            provider["last_result"] = _allowed(
                (results or {}).get(provider_id, "not_run"), RESULT_STATES
            )
            override = _LOCATION_OVERRIDES.get(provider_id)
            if override is not None and check_setup:
                provider["custom_location"] = bool(os.environ.get(override))
        providers.append(provider)
    return {
        "schema_version": 1,
        "app_version": _version(__version__),
        "app_build": "packaged" if getattr(sys, "frozen", False) else "source",
        "os": OPERATING_SYSTEMS.get(sys.platform, UNKNOWN),
        "os_version": _os_version(),
        "architecture": ARCHITECTURES.get(platform.machine().casefold(), UNKNOWN),
        "python_version": _version(platform.python_version()),
        "tk_version": _version(tk_version),
        "settings": _allowed(settings_state, SETTINGS_STATES),
        "refresh_minutes": settings.refresh_minutes,
        "always_on_top": settings.always_on_top,
        "providers": providers,
    }


def diagnostics_from_store(store: WidgetSettingsStore) -> dict[str, Any]:
    try:
        settings, state = store.load(), "loaded"
    except (OSError, ValueError):
        settings, state = WidgetSettings(), "unreadable"
    return build_diagnostics(settings, settings_state=state)
