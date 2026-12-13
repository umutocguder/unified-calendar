# Created by 11Hopem
# Copyright (c) 2026 11Hopem. All rights reserved.
# Licensed under the 11Hopem Proprietary License.

import datetime
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List
from zoneinfo import ZoneInfo

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.daily_rollover import (
    DailyRolloverEngine,
    is_sport_event,
    is_true_daily_recurrence,
    master_occurs_on_date,
)
from src.google_calendar_client import GoogleCalendarClient
from src.telemetry import TelemetryLogger, scrub_sensitive_data


class FakeCalendarBackend:
    """In-memory Google Calendar backend for deterministic unit tests."""

    def __init__(self, events: List[Dict[str, Any]], masters: Dict[str, Dict[str, Any]]):
        self.events = events
        self.masters = masters
        self.deleted_instance_ids: List[str] = []
        self.deleted_single_ids: List[str] = []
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

    def delete_single_non_recurring_event(
        self,
        calendar_id: str,
        single_event: Dict[str, Any],
    ) -> bool:
        self.deleted_single_ids.append(single_event["id"])
        self.events = [ev for ev in self.events if ev["id"] != single_event["id"]]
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

    def test_sport_event_detection_without_false_positives(self):
        self.assertTrue(is_sport_event({"summary": "koşu", "location": "Konya Millet Bahçesi"}))
        self.assertTrue(
            is_sport_event(
                {"summary": "ısınma pull soğuma shower bag", "location": "Yüzde Yüz Spor Merkezi"}
            )
        )
        self.assertTrue(is_sport_event({"summary": "swim shower bag", "location": "Yüzde Yüz Spor Merkezi"}))
        self.assertTrue(is_sport_event({"summary": "mobility ", "location": "*Home"}))
        self.assertTrue(is_sport_event({"summary": "Akşam gym", "location": None}))
        self.assertFalse(
            is_sport_event(
                {
                    "summary": "domestos, su, şartel, ısınma, teeth, hamza, ,trash window, kilitle",
                    "location": "Home",
                }
            )
        )
        self.assertFalse(is_sport_event({"summary": "git push & pull request review", "location": "Comp"}))

    def test_master_occurs_on_date(self):
        tz = ZoneInfo("Europe/Istanbul")
        weekday_master = {
            "id": "m_elif",
            "start": {"dateTime": "2026-11-01T12:00:00+03:00"},
            "recurrence": ["RRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR"],
        }
        # 2026-12-14 is Monday, 2026-12-15 is Tuesday, 2026-12-19 is Saturday
        self.assertTrue(master_occurs_on_date(weekday_master, datetime.date(2026, 12, 14), tz))
        self.assertTrue(master_occurs_on_date(weekday_master, datetime.date(2026, 12, 15), tz))
        self.assertFalse(master_occurs_on_date(weekday_master, datetime.date(2026, 12, 19), tz))

    def test_rollover_cleanup_sport_and_moved_routines(self):
        # Test date: Tuesday 2026-12-15
        masters = {
            "m_daily_sleep": {
                "id": "m_daily_sleep",
                "start": {"dateTime": "2026-04-01T01:00:00+03:00"},
                "recurrence": ["RRULE:FREQ=DAILY"],
            },
            "m_daily_charge": {
                "id": "m_daily_charge",
                "start": {"dateTime": "2026-11-01T12:45:00+03:00"},
                "recurrence": ["RRULE:FREQ=DAILY"],
            },
            "m_weekday_elif": {
                "id": "m_weekday_elif",
                "start": {"dateTime": "2026-11-02T12:00:00+03:00"},
                "recurrence": ["RRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR"],
            },
            "m_weekday_mail": {
                "id": "m_weekday_mail",
                "start": {"dateTime": "2026-11-02T09:45:00+03:00"},
                "recurrence": ["RRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR"],
            },
            "m_weekly_sport_swim": {
                "id": "m_weekly_sport_swim",
                "start": {"dateTime": "2026-11-02T19:30:00+03:00"},
                "recurrence": ["RRULE:FREQ=WEEKLY"],
            },
            "m_monthly_teeth": {
                "id": "m_monthly_teeth",
                "start": {"dateTime": "2026-06-01T07:30:00+03:00"},
                "recurrence": ["RRULE:FREQ=MONTHLY;BYMONTHDAY=1"],
            },
            "m_yearly": {
                "id": "m_yearly",
                "start": {"date": "2025-11-30"},
                "recurrence": ["RRULE:FREQ=YEARLY"],
            },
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
                "id": "m_daily_sleep_20261214",
                "recurringEventId": "m_daily_sleep",
                "summary": "sleep",
                "start": {"dateTime": "2026-12-14T01:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-14T09:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Yesterday weekly sport recurring instance -> delete single instance (never carry over)
            {
                "id": "m_weekly_sport_swim_20261214",
                "recurringEventId": "m_weekly_sport_swim",
                "summary": "swim shower bag",
                "location": "Yüzde Yüz Spor Merkezi",
                "start": {"dateTime": "2026-12-14T19:30:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-14T21:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Yesterday one-off sport event -> delete single event (never carry over)
            {
                "id": "single_past_sport_kosu",
                "summary": "Akşam koşu",
                "start": {"dateTime": "2026-12-14T20:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-14T20:45:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Yesterday detached/dragged routine ('elif' occurs on Tuesday too) -> do NOT carry to today
            {
                "id": "detached_yesterday_elif",
                "summary": "elif",
                "start": {"dateTime": "2026-12-14T17:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-14T18:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Today's recurring elif (helps index 'elif' as active routine on Tuesday)
            {
                "id": "m_weekday_elif_20261215",
                "recurringEventId": "m_weekday_elif",
                "summary": "elif",
                "start": {"dateTime": "2026-12-15T12:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-15T18:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Friday weekday mail (next day Saturday had no mail, keeps recurringEventId) -> untouched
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
            # Monthly teeth anchor in upcoming days (only 1st of month -> NOT Dec 15!)
            {
                "id": "m_monthly_teeth_20270101",
                "recurringEventId": "m_monthly_teeth",
                "summary": "teeth",
                "start": {"dateTime": "2027-01-01T07:30:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2027-01-01T08:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Past single 'teeth' on Dec 14 -> should STILL roll to today (Dec 15) because monthly teeth isn't on Dec 15
            {
                "id": "single_past_teeth",
                "summary": "teeth",
                "start": {"dateTime": "2026-12-14T16:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-14T16:30:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Past single afternoon task (2026-12-13) -> move to today (2026-12-15)
            {
                "id": "single_past_task",
                "summary": "Send invoice",
                "start": {"dateTime": "2026-12-13T15:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-13T15:30:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Past single morning task (yesterday 07:30) -> shift to today + 6 days (2026-12-21)
            {
                "id": "single_past_morning_task",
                "summary": "Review tax",
                "start": {"dateTime": "2026-12-14T07:30:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-14T08:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Past cross-midnight single task -> move to today 23:00 -> tomorrow 01:00
            {
                "id": "single_cross_midnight",
                "summary": "Night deploy",
                "start": {"dateTime": "2026-12-14T23:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-15T01:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Past single all-day -> untouched
            {
                "id": "single_all_day",
                "summary": "Trip",
                "start": {"date": "2026-12-14"},
                "end": {"date": "2026-12-15"},
            },
            # Past daily all-day routine -> delete single instance
            {
                "id": "m_daily_all_day_20261214",
                "recurringEventId": "m_daily_charge",
                "summary": "REMEMBER",
                "start": {"date": "2026-12-14"},
                "end": {"date": "2026-12-15"},
            },
            # Today's daily sleep (01:00-09:00) -> untouched
            {
                "id": "m_daily_sleep_20261215",
                "recurringEventId": "m_daily_sleep",
                "summary": "sleep",
                "start": {"dateTime": "2026-12-15T01:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-15T09:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Today's morning backlog item (06:45) -> shift +6 days to 2026-12-21
            {
                "id": "today_morning_abb",
                "summary": "ABB",
                "start": {"dateTime": "2026-12-15T06:45:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-15T07:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Today's zero-duration morning backlog item (08:15) -> shift +6 days
            {
                "id": "today_morning_zero",
                "summary": "Miss betty",
                "start": {"dateTime": "2026-12-15T08:15:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-15T08:15:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Today's 09:00 sharp single task -> stays on today
            {
                "id": "today_0900",
                "summary": "Morning standup",
                "start": {"dateTime": "2026-12-15T09:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-15T09:30:00+03:00", "timeZone": "Europe/Istanbul"},
            },
        ]

        backend = FakeCalendarBackend(events=events, masters=masters)
        engine = DailyRolloverEngine(
            backend=backend,
            request_delay_seconds=0,
            telemetry=self.telemetry,
        )

        # Dry run first must make zero writes
        dry_report = engine.run(today=datetime.date(2026, 12, 15), dry_run=True)
        self.assertEqual(len(backend.deleted_instance_ids), 0)
        self.assertEqual(len(backend.deleted_single_ids), 0)
        self.assertEqual(len(backend.patched_events), 0)
        self.assertEqual(len(dry_report.deleted_daily_instances), 3)
        self.assertEqual(len(dry_report.deleted_sport_events), 2)
        self.assertEqual(len(dry_report.rolled_to_today), 3)
        self.assertEqual(len(dry_report.shifted_morning_to_plus_6), 3)
        self.assertEqual(dry_report.skipped_next_day_routine, 1)

        # Live run applies updates
        report = engine.run(today=datetime.date(2026, 12, 15), dry_run=False)
        self.assertEqual(
            set(backend.deleted_instance_ids),
            {
                "m_daily_charge_20261115",
                "m_daily_sleep_20261214",
                "m_daily_all_day_20261214",
                "m_weekly_sport_swim_20261214",
            },
        )
        self.assertEqual(backend.deleted_single_ids, ["single_past_sport_kosu"])
        self.assertEqual(report.skipped_non_daily_recurring, 2)
        self.assertEqual(report.skipped_next_day_routine, 1)
        self.assertEqual(report.skipped_all_day, 1)

        by_id = {ev["id"]: ev for ev in backend.events}
        self.assertEqual(by_id["single_past_task"]["start"]["dateTime"], "2026-12-15T15:00:00+03:00")
        self.assertEqual(by_id["single_past_teeth"]["start"]["dateTime"], "2026-12-15T16:00:00+03:00")
        self.assertEqual(by_id["single_past_morning_task"]["start"]["dateTime"], "2026-12-21T07:30:00+03:00")
        self.assertEqual(by_id["single_cross_midnight"]["start"]["dateTime"], "2026-12-15T23:00:00+03:00")
        self.assertEqual(by_id["single_cross_midnight"]["end"]["dateTime"], "2026-12-16T01:00:00+03:00")
        self.assertEqual(by_id["today_morning_abb"]["start"]["dateTime"], "2026-12-21T06:45:00+03:00")
        self.assertEqual(by_id["today_morning_zero"]["start"]["dateTime"], "2026-12-21T08:15:00+03:00")
        self.assertEqual(by_id["today_0900"]["start"]["dateTime"], "2026-12-15T09:00:00+03:00")
        # Detached yesterday routine must remain untouched (not carried over to today)
        self.assertEqual(by_id["detached_yesterday_elif"]["start"]["dateTime"], "2026-12-14T17:00:00+03:00")
        self.assertIn("m_weekday_mail_20261211", by_id)
        self.assertIn("m_yearly_20261130", by_id)
        self.assertIn("m_daily_sleep_20261215", by_id)

        # Second run on the same day must be an idempotent no-op
        backend.deleted_instance_ids.clear()
        backend.deleted_single_ids.clear()
        backend.patched_events.clear()
        second_report = engine.run(today=datetime.date(2026, 12, 15), dry_run=False)
        self.assertEqual(len(second_report.deleted_daily_instances), 0)
        self.assertEqual(len(second_report.deleted_sport_events), 0)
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
        with self.assertRaises(ValueError):
            client.delete_single_non_recurring_event(
                "umutocgdr@gmail.com",
                {"id": "inst_1", "recurringEventId": "master_1"},
            )
        with self.assertRaises(ValueError):
            client.delete_single_non_recurring_event(
                "umutocgdr@gmail.com",
                {"id": "master_1", "recurrence": ["RRULE:FREQ=DAILY"]},
            )

    def test_telemetry_scrubbing(self):
        cleaned = scrub_sensitive_data({"access_token": "abc", "note": "call +905551234567"})
        self.assertEqual(cleaned["access_token"], "***REDACTED***")
        self.assertIn("***PHONE_REDACTED***", cleaned["note"])


if __name__ == "__main__":
    unittest.main()
