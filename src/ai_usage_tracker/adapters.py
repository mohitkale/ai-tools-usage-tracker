"""The provider-adapter interface. See docs/provider-adapters.md."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .model import ProviderSnapshot
from .providers.antigravity import read_antigravity_usage
from .providers.codex import read_rate_limits, resolve_codex_executable
from .providers.cursor import read_cursor_usage
from .providers.devin import read_devin_usage
from .providers.github_copilot import (
    GitHubCopilotProbeError,
    read_copilot_cli_usage,
    safe_error_guidance,
    safe_error_status,
)


@dataclass(frozen=True, slots=True)
class SafeError:
    """Fixed text that is safe to show. It never contains exception content."""

    status: str
    detail: str


@dataclass(frozen=True, slots=True)
class ProviderAdapter:
    """One provider that the widget reads on every refresh.

    ``read`` takes no arguments, runs on a background thread, and is called only
    after the user enables the provider. It returns a normalized snapshot or
    raises. ``explain`` may turn an exception into fixed text. Without it, the
    widget shows a generic message.
    """

    id: str
    read: Callable[[], ProviderSnapshot]
    explain: Callable[[Exception], SafeError | None] | None = None


def _read_codex() -> ProviderSnapshot:
    return read_rate_limits(resolve_codex_executable())


def _explain_copilot(error: Exception) -> SafeError | None:
    if not isinstance(error, GitHubCopilotProbeError):
        return None
    return SafeError(safe_error_status(error), safe_error_guidance(error))


# Claude Code is not listed. It sends usage to its status-line command, so the
# widget reads the snapshot that command stored instead of calling a provider.
PUSH_PROVIDERS = frozenset({"claude"})
ADAPTERS = {
    adapter.id: adapter
    for adapter in (
        ProviderAdapter("cursor", read_cursor_usage),
        ProviderAdapter("codex", _read_codex),
        ProviderAdapter("devin", read_devin_usage),
        ProviderAdapter("antigravity", read_antigravity_usage),
        ProviderAdapter("github_copilot", read_copilot_cli_usage, _explain_copilot),
    )
}
