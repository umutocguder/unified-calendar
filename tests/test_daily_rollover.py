# Created by 11Hopem
# Copyright (c) 2026 11Hopem. All rights reserved.
# Licensed under the 11Hopem Proprietary License.

import datetime
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.daily_rollover import DailyRolloverEngine, is_true_daily_recurrence
from src.google_calendar_client import GoogleCalendarClient
from src.telemetry import TelemetryLogger, scrub_sensitive_data


class FakeCalendarBackend:
    """In-memory Google Calendar backend for deterministic unit tests."""

    def __init__(self, events: List[Dict[str, Any]], masters: Dict[str, Dict[str, Any]]):
        self.events = events
        self.masters = masters
        self.deleted_instance_ids: List[str] = []
        self.patched_events: List[Dict[str, Any]] = []

    def list_raw_events(
        self,
        calendar_id: str,
        time_min: datetime.datetime,
        time_max: datetime.datetime,
        single_events: bool = True,
        page_size: int = 250,
    ) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        for ev in self.events:
            start_info = ev.get("start", {})
            end_info = ev.get("end", {})
            if "dateTime" in start_info:
                s = datetime.datetime.fromisoformat(start_info["dateTime"])
                e = datetime.datetime.fromisoformat(end_info["dateTime"])
            else:
                s_d = datetime.date.fromisoformat(start_info["date"])
                e_d = datetime.date.fromisoformat(end_info["date"])
                s = datetime.datetime.combine(s_d, datetime.time.min, tzinfo=time_min.tzinfo)
                e = datetime.datetime.combine(e_d, datetime.time.min, tzinfo=time_min.tzinfo)
            # Mimic Google Calendar overlap filter: [start, end) overlaps [time_min, time_max)
            # Zero-duration point events at s == time_min are also included if time_min <= s < time_max.
            if (s < time_max and e > time_min) or (s == e and time_min <= s < time_max):
                results.append(ev)
        return results

    def get_event(self, calendar_id: str, event_id: str) -> Dict[str, Any]:
        return self.masters[event_id]

    def patch_event_times(
        self,
        calendar_id: str,
        event_id: str,
        start_payload: Dict[str, Any],
        end_payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        self.patched_events.append(
            {"event_id": event_id, "start": start_payload, "end": end_payload}
        )
        for ev in self.events:
            if ev["id"] == event_id:
                ev["start"] = dict(start_payload)
                ev["end"] = dict(end_payload)
                return ev
        raise KeyError(event_id)

    def delete_single_recurring_instance(
        self,
        calendar_id: str,
        instance_event: Dict[str, Any],
    ) -> bool:
        self.deleted_instance_ids.append(instance_event["id"])
        self.events = [ev for ev in self.events if ev["id"] != instance_event["id"]]
        return True


class TestDailyRollover(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.telemetry = TelemetryLogger(
            log_dir=Path(self.tmpdir.name),
            cloud_enabled=False,
        )

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_true_daily_recurrence_detection(self):
        self.assertTrue(is_true_daily_recurrence(["RRULE:FREQ=DAILY"]))
        self.assertTrue(is_true_daily_recurrence(["EXDATE:20261201T010000", "RRULE:FREQ=DAILY;UNTIL=20270101T205959Z"]))
        self.assertTrue(is_true_daily_recurrence(["RRULE:FREQ=DAILY;INTERVAL=1"]))
        self.assertTrue(is_true_daily_recurrence(["RRULE:FREQ=DAILY;BYDAY=MO,TU,WE,TH,FR,SA,SU"]))
        self.assertFalse(is_true_daily_recurrence(["RRULE:FREQ=DAILY;INTERVAL=2"]))
        self.assertFalse(is_true_daily_recurrence(["RRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR"]))
        self.assertFalse(is_true_daily_recurrence(["RRULE:FREQ=WEEKLY"]))
        self.assertFalse(is_true_daily_recurrence(["RRULE:FREQ=YEARLY"]))
        self.assertFalse(is_true_daily_recurrence(None))

    def test_rollover_cleanup_and_morning_shift(self):
        masters = {
            "m_daily_sleep": {"id": "m_daily_sleep", "recurrence": ["RRULE:FREQ=DAILY"]},
            "m_daily_charge": {"id": "m_daily_charge", "recurrence": ["RRULE:FREQ=DAILY"]},
            "m_weekday_mail": {"id": "m_weekday_mail", "recurrence": ["RRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR"]},
            "m_yearly": {"id": "m_yearly", "recurrence": ["RRULE:FREQ=YEARLY"]},
        }
        events = [
            # Nov old daily instance -> delete
            {
                "id": "m_daily_charge_20261115",
                "recurringEventId": "m_daily_charge",
                "summary": "charge",
                "start": {"dateTime": "2026-11-15T12:45:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-11-15T13:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Yesterday daily sleep -> delete
            {
                "id": "m_daily_sleep_20261212",
                "recurringEventId": "m_daily_sleep",
                "summary": "sleep",
                "start": {"dateTime": "2026-12-12T01:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-12T09:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Yesterday weekday mail -> untouched
            {
                "id": "m_weekday_mail_20261211",
                "recurringEventId": "m_weekday_mail",
                "summary": "*Mail",
                "start": {"dateTime": "2026-12-11T09:45:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-11T09:50:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Past yearly -> untouched
            {
                "id": "m_yearly_20261130",
                "recurringEventId": "m_yearly",
                "summary": "memorial",
                "start": {"date": "2026-11-30"},
                "end": {"date": "2026-12-01"},
            },
            # Past single afternoon task (2 days ago) -> move to today (2026-12-13)
            {
                "id": "single_past_task",
                "summary": "Send invoice",
                "start": {"dateTime": "2026-12-11T15:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-11T15:30:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Past single morning task (yesterday 07:30) -> shift to today + 6 days (2026-12-19)
            {
                "id": "single_past_morning_task",
                "summary": "Review tax",
                "start": {"dateTime": "2026-12-12T07:30:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-12T08:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Past daily all-day routine -> delete single instance
            {
                "id": "m_daily_all_day_20261212",
                "recurringEventId": "m_daily_charge",
                "summary": "REMEMBER",
                "start": {"date": "2026-12-12"},
                "end": {"date": "2026-12-13"},
            },
            # Past cross-midnight single task -> move to today 23:00 -> tomorrow 01:00
            {
                "id": "single_cross_midnight",
                "summary": "Night deploy",
                "start": {"dateTime": "2026-12-12T23:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-13T01:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Past single all-day -> untouched
            {
                "id": "single_all_day",
                "summary": "Trip",
                "start": {"date": "2026-12-12"},
                "end": {"date": "2026-12-13"},
            },
            # Today's daily sleep (01:00-09:00) -> untouched
            {
                "id": "m_daily_sleep_20261213",
                "recurringEventId": "m_daily_sleep",
                "summary": "sleep",
                "start": {"dateTime": "2026-12-13T01:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-13T09:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Today's morning backlog item (06:45) -> shift +6 days to 2026-12-19
            {
                "id": "today_morning_abb",
                "summary": "ABB",
                "start": {"dateTime": "2026-12-13T06:45:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-13T07:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Today's zero-duration morning backlog item (08:15) -> shift +6 days
            {
                "id": "today_morning_zero",
                "summary": "Miss betty",
                "start": {"dateTime": "2026-12-13T08:15:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-13T08:15:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Today's 09:00 sharp single task -> stays on today
            {
                "id": "today_0900",
                "summary": "Morning standup",
                "start": {"dateTime": "2026-12-13T09:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-13T09:30:00+03:00", "timeZone": "Europe/Istanbul"},
            },
        ]

        backend = FakeCalendarBackend(events=events, masters=masters)
        engine = DailyRolloverEngine(
            backend=backend,
            request_delay_seconds=0,
            telemetry=self.telemetry,
        )

        # Dry run first must make zero writes
        dry_report = engine.run(today=datetime.date(2026, 12, 13), dry_run=True)
        self.assertEqual(len(backend.deleted_instance_ids), 0)
        self.assertEqual(len(backend.patched_events), 0)
        self.assertEqual(len(dry_report.deleted_daily_instances), 3)
        self.assertEqual(len(dry_report.rolled_to_today), 2)
        self.assertEqual(len(dry_report.shifted_morning_to_plus_6), 3)

        # Live run applies updates
        report = engine.run(today=datetime.date(2026, 12, 13), dry_run=False)
        self.assertEqual(
            set(backend.deleted_instance_ids),
            {"m_daily_charge_20261115", "m_daily_sleep_20261212", "m_daily_all_day_20261212"},
        )
        self.assertEqual(report.skipped_non_daily_recurring, 2)
        self.assertEqual(report.skipped_all_day, 1)

        by_id = {ev["id"]: ev for ev in backend.events}
        self.assertEqual(by_id["single_past_task"]["start"]["dateTime"], "2026-12-13T15:00:00+03:00")
        self.assertEqual(by_id["single_past_morning_task"]["start"]["dateTime"], "2026-12-19T07:30:00+03:00")
        self.assertEqual(by_id["single_cross_midnight"]["start"]["dateTime"], "2026-12-13T23:00:00+03:00")
        self.assertEqual(by_id["single_cross_midnight"]["end"]["dateTime"], "2026-12-14T01:00:00+03:00")
        self.assertEqual(by_id["today_morning_abb"]["start"]["dateTime"], "2026-12-19T06:45:00+03:00")
        self.assertEqual(by_id["today_morning_zero"]["start"]["dateTime"], "2026-12-19T08:15:00+03:00")
        self.assertEqual(by_id["today_0900"]["start"]["dateTime"], "2026-12-13T09:00:00+03:00")
        self.assertIn("m_weekday_mail_20261211", by_id)
        self.assertIn("m_yearly_20261130", by_id)
        self.assertIn("m_daily_sleep_20261213", by_id)

        # Second run on the same day must be an idempotent no-op
        backend.deleted_instance_ids.clear()
        backend.patched_events.clear()
        second_report = engine.run(today=datetime.date(2026, 12, 13), dry_run=False)
        self.assertEqual(len(second_report.deleted_daily_instances), 0)
        self.assertEqual(len(second_report.rolled_to_today), 0)
        self.assertEqual(len(second_report.shifted_morning_to_plus_6), 0)

    def test_delete_guard_blocks_master_and_single_events(self):
        client = GoogleCalendarClient(Path("missing.json"), Path("missing_token.json"))
        with self.assertRaises(ValueError):
            client.delete_single_recurring_instance("umutocgdr@gmail.com", {"id": "single_1"})
        with self.assertRaises(ValueError):
            client.delete_single_recurring_instance(
                "umutocgdr@gmail.com",
                {"id": "master_1", "recurringEventId": "master_1"},
            )
        with self.assertRaises(ValueError):
            client.delete_single_recurring_instance(
                "umutocgdr@gmail.com",
                {"id": "inst_1", "recurringEventId": "master_1", "recurrence": ["RRULE:FREQ=DAILY"]},
            )

    def test_telemetry_scrubbing(self):
        cleaned = scrub_sensitive_data({"access_token": "abc", "note": "call +905551234567"})
        self.assertEqual(cleaned["access_token"], "***REDACTED***")
        self.assertIn("***PHONE_REDACTED***", cleaned["note"])


if __name__ == "__main__":
    unittest.main()
