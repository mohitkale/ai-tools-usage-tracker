from __future__ import annotations

from datetime import UTC, datetime
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from ai_usage_tracker.model import DataSource, SnapshotStatus
from ai_usage_tracker.providers.devin import (
    DEVIN_PLAN_KEY_PREFIX,
    LEGACY_DEVIN_PLAN_KEY,
    DevinProbeError,
    parse_cached_plan,
    read_devin_usage,
)
from ai_usage_tracker.widget import display_from_snapshot


NOW = datetime(2026, 7, 23, tzinfo=UTC)
DAILY_RESET = 1784937600  # 2026-07-25
WEEKLY_RESET = 1785369600  # 2026-07-30


def _paid_plan(**overrides: object) -> dict[str, object]:
    return {
        "planName": "CANARY_PRIVATE_PLAN",
        "accountIdentityText": "canary@example.invalid - CANARY_TEAM",
        "dailyRemainingPercent": 98,
        "weeklyRemainingPercent": 40,
        "dailyResetAtUnix": DAILY_RESET,
        "weeklyResetAtUnix": WEEKLY_RESET,
        "hideDailyQuota": False,
        "hideWeeklyQuota": False,
        "remainingMessages": -1,
        "totalMessages": -1,
        "endTimestamp": 1791888110000,
        **overrides,
    }


def _parse(document: object):
    return parse_cached_plan(json.dumps(document).encode(), collected_at=NOW, now=NOW)


class DevinPlanParserTests(unittest.TestCase):
    def test_reads_flat_plan_without_strings(self) -> None:
        snapshot = _parse(_paid_plan())

        self.assertEqual(snapshot.source, DataSource.PRIVATE_LOCAL_STATE)
        self.assertEqual(
            [(window.id, window.used_percent) for window in snapshot.windows],
            [("daily", 2), ("weekly", 60)],
        )
        self.assertEqual(
            snapshot.windows[0].resets_at, datetime.fromtimestamp(DAILY_RESET, UTC)
        )
        self.assertNotIn("canary", json.dumps(snapshot.to_dict()).casefold())

    def test_reads_free_plan_messages(self) -> None:
        snapshot = _parse(
            {"remainingMessages": 2000, "totalMessages": 2500, "endTimestamp": 0}
        )
        self.assertEqual(snapshot.windows[0].used, 500)
        self.assertEqual(snapshot.windows[0].used_percent, 20)

    def test_hidden_and_expired_windows_are_dropped(self) -> None:
        snapshot = _parse(_paid_plan(hideDailyQuota=True))
        self.assertEqual([window.id for window in snapshot.windows], ["weekly"])

        snapshot = _parse(_paid_plan(dailyResetAtUnix=1784700000))
        self.assertEqual([window.id for window in snapshot.windows], ["weekly"])

    def test_plan_with_nothing_current_is_no_data(self) -> None:
        snapshot = _parse(
            _paid_plan(dailyResetAtUnix=1784700000, weeklyResetAtUnix=1784700000)
        )
        self.assertEqual(snapshot.status, SnapshotStatus.NO_DATA)

    def test_still_reads_the_older_nested_plan(self) -> None:
        snapshot = _parse(
            {
                "planName": "CANARY_PRIVATE_PLAN",
                "quotaUsage": {
                    "dailyRemainingPercent": 75,
                    "dailyResetAtUnix": DAILY_RESET,
                    "weeklyRemainingPercent": 40,
                    "weeklyResetAtUnix": WEEKLY_RESET,
                },
                "usage": {
                    "messages": 2500,
                    "usedMessages": 250,
                    "flowActions": 500,
                    "usedFlowActions": 25,
                    "flexCredits": 0,
                    "usedFlexCredits": 0,
                },
            }
        )
        self.assertEqual(snapshot.status, SnapshotStatus.AVAILABLE)
        self.assertEqual(snapshot.windows[0].used_percent, 25)
        self.assertEqual(snapshot.windows[1].used_percent, 60)
        self.assertEqual(snapshot.windows[2].used, 250)
        self.assertNotIn("CANARY", json.dumps(snapshot.to_dict()))

    def test_non_numeric_values_fail_closed(self) -> None:
        for value in (True, "98", [98]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                _parse(_paid_plan(dailyRemainingPercent=value))

    def test_figures_are_never_presented_as_live(self) -> None:
        snapshot = parse_cached_plan(
            json.dumps(_paid_plan(dailyResetAtUnix=0, weeklyResetAtUnix=0)).encode()
        )
        self.assertEqual(display_from_snapshot(snapshot).status_text, "Cached")


class DevinDatabaseTests(unittest.TestCase):
    def _read(self, *rows: tuple[str, object]):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "state.vscdb"
            connection = sqlite3.connect(database)
            connection.execute("CREATE TABLE ItemTable (key TEXT UNIQUE, value TEXT)")
            connection.execute(
                "INSERT INTO ItemTable VALUES (?, ?)",
                ("secret://devin-auth", "CANARY_SECRET_TOKEN"),
            )
            connection.executemany(
                "INSERT INTO ItemTable VALUES (?, ?)",
                [(key, json.dumps(value)) for key, value in rows],
            )
            connection.commit()
            connection.close()
            return read_devin_usage(database)

    @staticmethod
    def _messages(used: int, end: int = 0) -> dict[str, int]:
        return {
            "remainingMessages": 10 - used,
            "totalMessages": 10,
            "endTimestamp": end,
        }

    def test_prefers_the_account_record_with_the_latest_plan(self) -> None:
        snapshot = self._read(
            (LEGACY_DEVIN_PLAN_KEY, self._messages(1, 900)),
            (f"{DEVIN_PLAN_KEY_PREFIX}:user-CANARY_A", self._messages(2, 100)),
            (f"{DEVIN_PLAN_KEY_PREFIX}:user-CANARY_B", self._messages(3, 200)),
        )
        self.assertEqual(snapshot.windows[0].used, 3)
        self.assertNotIn("CANARY", json.dumps(snapshot.to_dict()))

    def test_falls_back_to_the_older_record(self) -> None:
        snapshot = self._read(
            (LEGACY_DEVIN_PLAN_KEY, {"usage": {"messages": 10, "usedMessages": 2}})
        )
        self.assertEqual(snapshot.windows[0].used, 2)

    def test_similar_keys_are_not_read(self) -> None:
        with self.assertRaises(DevinProbeError):
            self._read((f"{DEVIN_PLAN_KEY_PREFIX}Backup", self._messages(1)))


if __name__ == "__main__":
    unittest.main()
