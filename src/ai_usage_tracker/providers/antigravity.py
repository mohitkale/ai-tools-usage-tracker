from __future__ import annotations

from datetime import UTC, datetime
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
from threading import Thread
import time
from typing import Any, BinaryIO, Sequence

from ..model import DataSource, ProviderSnapshot, QuotaWindow, SnapshotStatus, utc_now
from ..security import absolute_environment_path


# `agy usage --json` arrived in 1.5.22. 1.5.28 added `agy login --status` and
# stopped reporting a missing count as zero remaining, so it is the oldest
# version this adapter trusts.
MINIMUM_AGY_VERSION = (1, 5, 28)
MAX_REPORT_BYTES = 1024 * 1024
MAX_VERSION_BYTES = 256
MAX_GROUPS = 16
MAX_BUCKETS_PER_GROUP = 16
MAX_WINDOWS = 12
# A cold start of the official CLI can take more than a minute.
DEFAULT_TIMEOUT_SECONDS = 90.0
VERSION_PATTERN = re.compile(rb"\s*v?(\d{1,4})\.(\d{1,4})\.(\d{1,4})\s*")

WINDOW_KINDS = {
    "5h": ("5h", "5 hour", 5 * 60 * 60),
    "weekly": ("weekly", "weekly", 7 * 24 * 60 * 60),
}


class AntigravityProbeError(RuntimeError):
    """A deliberately non-sensitive Antigravity CLI failure."""


def _usable_executable(candidate: Path) -> Path | None:
    try:
        resolved = candidate.resolve()
    except OSError:
        return None
    if not resolved.is_file():
        return None
    if os.name != "nt" and not os.access(resolved, os.X_OK):
        return None
    return resolved


def resolve_agy_executable() -> Path:
    """Find the official CLI in its installer's own target, then on PATH."""
    candidates: list[Path] = []
    if os.name == "nt":
        local_app_data = absolute_environment_path("LOCALAPPDATA")
        if local_app_data:
            candidates.append(local_app_data / "agy" / "bin" / "agy.exe")
    else:
        candidates.append(Path.home() / ".local" / "bin" / "agy")
    discovered = shutil.which("agy")
    if discovered:
        candidates.append(Path(discovered))
    for candidate in candidates:
        resolved = _usable_executable(candidate)
        if resolved is not None:
            return resolved
    raise AntigravityProbeError("Antigravity CLI was not found")


def _minimal_environment() -> dict[str, str]:
    # API-key and token variables are intentionally excluded. The CLI uses its
    # own saved login, which on Linux needs the session bus to reach the keyring.
    allowed = {
        "APPDATA",
        "COMSPEC",
        "DBUS_SESSION_BUS_ADDRESS",
        "HOME",
        "LANG",
        "LC_ALL",
        "LOCALAPPDATA",
        "PATH",
        "PATHEXT",
        "SYSTEMROOT",
        "TEMP",
        "TMP",
        "TMPDIR",
        "USERPROFILE",
        "WINDIR",
        "XDG_CONFIG_HOME",
        "XDG_DATA_HOME",
        "XDG_RUNTIME_DIR",
    }
    environment = {key: value for key, value in os.environ.items() if key in allowed}
    environment["NO_COLOR"] = "1"
    # Versions before 1.6.2 honor only the literal "true".
    environment["AGY_CLI_DISABLE_AUTO_UPDATE"] = "true"
    return environment


def _stop(process: subprocess.Popen[bytes]) -> None:
    """Stop only the process group this adapter started."""
    if process.poll() is None:
        try:
            if os.name == "nt":
                process.kill()
            else:
                os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            process.kill()
    process.wait(timeout=5)


def _run(
    executable: Path,
    arguments: Sequence[str],
    *,
    deadline: float,
    limit: int,
) -> tuple[int, bytes]:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise AntigravityProbeError("Antigravity CLI timed out")
    with tempfile.TemporaryDirectory(prefix="ai-usage-agy-") as private_cwd:
        process = subprocess.Popen(
            [str(executable), *arguments],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            # The CLI can name the signed-in account on stderr.
            stderr=subprocess.DEVNULL,
            cwd=private_cwd,
            env=_minimal_environment(),
            shell=False,
            start_new_session=os.name != "nt",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        output: list[bytes] = []

        def read(stream: BinaryIO) -> None:
            try:
                output.append(stream.read(limit + 1))
            except (OSError, ValueError):
                pass

        assert process.stdout is not None
        reader = Thread(target=read, args=(process.stdout,), daemon=True)
        reader.start()
        try:
            reader.join(remaining)
            if reader.is_alive() or not output:
                raise AntigravityProbeError("Antigravity CLI timed out")
            if len(output[0]) > limit:
                raise AntigravityProbeError(
                    "Antigravity CLI output exceeded the size limit"
                )
            try:
                code = process.wait(max(deadline - time.monotonic(), 0.1))
            except subprocess.TimeoutExpired as exc:
                raise AntigravityProbeError("Antigravity CLI timed out") from exc
            return code, output[0]
        finally:
            _stop(process)
            reader.join(1)
            if not reader.is_alive():
                process.stdout.close()


def _parse_version(payload: bytes) -> tuple[int, int, int] | None:
    match = VERSION_PATTERN.fullmatch(payload)
    if match is None:
        return None
    major, minor, patch = (int(part) for part in match.groups())
    return major, minor, patch


def _reset_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value or len(value) > 64:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Antigravity reset time is invalid") from exc
    if parsed.tzinfo is None:
        raise ValueError("Antigravity reset time requires a timezone")
    # The CLI writes a zero timestamp when no reset is scheduled.
    return parsed.astimezone(UTC) if 2000 <= parsed.year <= 2100 else None


def _quantity(value: Any, field: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Antigravity {field} must be numeric")
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise ValueError(f"Antigravity {field} is out of range")
    return number


def _family(bucket_id: Any) -> tuple[str, str]:
    # Group and bucket names are provider-controlled text, so rows are labeled
    # from the reviewed identifiers only.
    if bucket_id in ("gemini-5h", "gemini-weekly"):
        return "gemini", "Gemini"
    if bucket_id in ("3p-5h", "3p-weekly"):
        return "third_party", "Claude/GPT"
    return "other", "Other"


def parse_usage_report(
    payload: bytes,
    *,
    source: DataSource = DataSource.OFFICIAL_LOCAL_PROCESS,
    collected_at: datetime | None = None,
) -> ProviderSnapshot:
    """Normalize quota limits; every other field in the report is discarded."""
    if len(payload) > MAX_REPORT_BYTES:
        raise ValueError("Antigravity usage report exceeds the size limit")
    try:
        document = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Antigravity usage report is not valid JSON") from exc
    if not isinstance(document, dict) or document.get("status") != "SUCCESS":
        raise ValueError("Antigravity usage report was not successful")
    command = document.get("command")
    data = command.get("data") if isinstance(command, dict) else None
    groups = data.get("groups") if isinstance(data, dict) else None
    if not isinstance(groups, list) or len(groups) > MAX_GROUPS:
        raise ValueError("Antigravity usage report has an unsupported format")

    windows: list[QuotaWindow] = []
    used_ids: set[str] = set()
    for group in groups:
        buckets = group.get("buckets") if isinstance(group, dict) else None
        if buckets is None:
            continue
        if not isinstance(buckets, list) or len(buckets) > MAX_BUCKETS_PER_GROUP:
            raise ValueError("Antigravity usage report has an unsupported format")
        for bucket in buckets:
            if not isinstance(bucket, dict):
                raise ValueError("Antigravity usage limit must be an object")
            # A disabled limit can still carry a full allowance that does not
            # apply, for example a 5-hour limit once the weekly one is spent.
            if bucket.get("disabled") is True:
                continue
            fraction = _quantity(bucket.get("remaining_fraction"), "remaining fraction")
            amount = _quantity(bucket.get("remaining_amount"), "remaining amount")
            if fraction is None and amount is None:
                continue
            family_id, family_label = _family(bucket.get("id"))
            kind = bucket.get("window")
            window_id, window_label, seconds = WINDOW_KINDS.get(
                kind if isinstance(kind, str) else "", ("quota", "quota", None)
            )
            base_id = f"{family_id}_{window_id}"
            unique_id, suffix = base_id, 2
            while unique_id in used_ids:
                unique_id = f"{base_id}_{suffix}"
                suffix += 1
            used_ids.add(unique_id)
            used_percent = (
                None if fraction is None else 100 - min(fraction, 1.0) * 100
            )
            windows.append(
                QuotaWindow(
                    id=unique_id,
                    label=f"{family_label} {window_label}",
                    unit="percent" if fraction is not None else "count",
                    remaining=amount if fraction is None else None,
                    used_percent=used_percent,
                    window_seconds=seconds,
                    resets_at=_reset_time(bucket.get("reset_time")),
                )
            )
    if len(windows) > MAX_WINDOWS:
        raise ValueError("Antigravity usage report has too many limits")

    # Stable sort: the shortest window leads, as it does for other providers.
    windows.sort(key=lambda window: window.window_seconds or math.inf)
    now = collected_at or utc_now()
    if not windows:
        return ProviderSnapshot(
            provider_id="antigravity",
            display_name="Antigravity",
            status=SnapshotStatus.NO_DATA,
            source=source,
            collected_at=now,
            message="Antigravity reported no metered limits for this account.",
        )
    return ProviderSnapshot(
        provider_id="antigravity",
        display_name="Antigravity",
        status=SnapshotStatus.AVAILABLE,
        source=source,
        collected_at=now,
        windows=tuple(windows),
    )


def read_antigravity_usage(
    executable: Path | None = None,
    *,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> ProviderSnapshot:
    """Ask the official CLI for quota. It never sees a prompt or starts a login."""
    if timeout_seconds <= 0 or timeout_seconds > 120:
        raise ValueError("Antigravity timeout must be between 0 and 120 seconds")
    agy = executable or resolve_agy_executable()
    deadline = time.monotonic() + timeout_seconds

    code, output = _run(agy, ("--version",), deadline=deadline, limit=MAX_VERSION_BYTES)
    version = _parse_version(output) if code == 0 else None
    if version is None or version < MINIMUM_AGY_VERSION:
        raise AntigravityProbeError("Antigravity CLI 1.5.28 or later is required")

    # Checked first so that a signed-out refresh cannot open a browser sign-in.
    code, _ = _run(
        agy, ("login", "--status"), deadline=deadline, limit=MAX_REPORT_BYTES
    )
    if code != 0:
        raise AntigravityProbeError("Antigravity CLI is not signed in")

    # The CLI log can contain the signed-in address, so it goes nowhere.
    code, output = _run(
        agy,
        ("--log-file", os.devnull, "usage", "--json"),
        deadline=deadline,
        limit=MAX_REPORT_BYTES,
    )
    if code != 0:
        raise AntigravityProbeError("Antigravity CLI could not report usage")
    try:
        return parse_usage_report(output)
    except ValueError as exc:
        raise AntigravityProbeError(
            "Antigravity CLI returned an unsupported usage report"
        ) from exc
