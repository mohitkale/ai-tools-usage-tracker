from __future__ import annotations

from datetime import UTC, datetime
import json
from typing import Any

from ..model import DataSource, ProviderSnapshot, QuotaWindow, SnapshotStatus, utc_now


MAX_STATUS_PAYLOAD_BYTES = 1024 * 1024


def _number(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a number")
    return float(value)


def _reset_time(value: Any, field: str) -> datetime | None:
    if value is None:
        return None
    timestamp = _number(value, field)
    if timestamp < 0:
        raise ValueError(f"{field} cannot be negative")
    return datetime.fromtimestamp(timestamp, tz=UTC)


def _spend_limit(value: Any) -> QuotaWindow:
    if not isinstance(value, dict):
        raise ValueError("Claude spend_limit must be an object")
    field = "rate_limits.spend_limit"
    # Claude reports more than 100 once the limit is exceeded.
    percentage = min(
        _number(value.get("used_percentage"), f"{field}.used_percentage"), 100
    )
    # The dollar amounts arrive later than the percentage and can be absent.
    used, limit = value.get("used_usd"), value.get("limit_usd")
    has_amounts = used is not None and limit is not None
    return QuotaWindow(
        id="spend_limit",
        label="Spend limit",
        unit="currency_cents" if has_amounts else "percent",
        used=_number(used, f"{field}.used_usd") * 100 if has_amounts else None,
        limit=_number(limit, f"{field}.limit_usd") * 100 if has_amounts else None,
        used_percent=percentage,
        resets_at=_reset_time(value.get("resets_at"), f"{field}.resets_at"),
    )


def parse_status_payload(
    payload: bytes,
    *,
    source: DataSource = DataSource.OFFICIAL_LOCAL_PAYLOAD,
    collected_at: datetime | None = None,
) -> ProviderSnapshot:
    if len(payload) > MAX_STATUS_PAYLOAD_BYTES:
        raise ValueError("Claude status payload exceeds the size limit")
    try:
        document = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Claude status payload is not valid JSON") from exc
    if not isinstance(document, dict):
        raise ValueError("Claude status payload must be a JSON object")

    rate_limits = document.get("rate_limits")
    now = collected_at or utc_now()
    if rate_limits is not None and not isinstance(rate_limits, dict):
        raise ValueError("Claude rate_limits must be an object")

    definitions = (
        ("five_hour", "5 hour", 5 * 60 * 60),
        ("seven_day", "7 day", 7 * 24 * 60 * 60),
    )
    windows: list[QuotaWindow] = []
    for window_id, label, seconds in definitions:
        raw_window = rate_limits.get(window_id) if isinstance(rate_limits, dict) else None
        if raw_window is None:
            continue
        if not isinstance(raw_window, dict):
            raise ValueError(f"Claude {window_id} rate limit must be an object")
        percentage = _number(
            raw_window.get("used_percentage"),
            f"rate_limits.{window_id}.used_percentage",
        )
        windows.append(
            QuotaWindow(
                id=window_id,
                label=label,
                unit="percent",
                used_percent=percentage,
                window_seconds=seconds,
                resets_at=_reset_time(
                    raw_window.get("resets_at"),
                    f"rate_limits.{window_id}.resets_at",
                ),
            )
        )

    spend_limit = rate_limits.get("spend_limit") if rate_limits else None
    if spend_limit is not None:
        windows.append(_spend_limit(spend_limit))

    if not windows:
        context_window = document.get("context_window")
        if context_window is not None and not isinstance(context_window, dict):
            raise ValueError("Claude context_window must be an object")
        context_percentage = (
            context_window.get("used_percentage")
            if isinstance(context_window, dict)
            else None
        )
        if context_percentage is not None:
            windows.append(
                QuotaWindow(
                    id="session_context",
                    label="Session context",
                    unit="percent",
                    used_percent=_number(
                        context_percentage,
                        "context_window.used_percentage",
                    ),
                )
            )

    if not windows:
        return ProviderSnapshot(
            provider_id="claude",
            display_name="Claude Code",
            status=SnapshotStatus.NO_DATA,
            source=source,
            collected_at=now,
            message="Claude supplied no subscription limits or session-context usage.",
        )
    return ProviderSnapshot(
        provider_id="claude",
        display_name="Claude Code",
        status=SnapshotStatus.AVAILABLE,
        source=source,
        collected_at=now,
        windows=tuple(windows),
    )
