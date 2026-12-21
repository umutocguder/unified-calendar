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
        self.assertTrue(
            is_true_daily_recurrence(
                ["EXDATE:20261201T010000", "RRULE:FREQ=DAILY;UNTIL=20270101T205959Z"]
            )
        )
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
        self.assertTrue(
            is_sport_event({"summary": "swim shower bag", "location": "Yüzde Yüz Spor Merkezi"})
        )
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
        self.assertFalse(
            is_sport_event({"summary": "git push & pull request review", "location": "Comp"})
        )

    def test_master_occurs_on_date(self):
        tz = ZoneInfo("Europe/Istanbul")
        weekday_master = {
            "id": "m_elif",
            "start": {"dateTime": "2026-11-01T12:00:00+03:00"},
            "recurrence": ["RRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR"],
        }
        self.assertTrue(master_occurs_on_date(weekday_master, datetime.date(2026, 12, 14), tz))
        self.assertTrue(master_occurs_on_date(weekday_master, datetime.date(2026, 12, 15), tz))
        self.assertFalse(master_occurs_on_date(weekday_master, datetime.date(2026, 12, 19), tz))

    def test_rollover_zero_events_left_in_past(self):
        # Test date: Monday 2026-12-21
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
            "m_weekday_code": {
                "id": "m_weekday_code",
                "start": {"dateTime": "2026-11-02T14:30:00+03:00"},
                "recurrence": ["RRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR"],
            },
            "m_weekly_turkcell": {
                "id": "m_weekly_turkcell",
                "start": {"dateTime": "2026-11-06T17:00:00+03:00"},
                "recurrence": ["RRULE:FREQ=WEEKLY"],
            },
            "m_weekly_electronic": {
                "id": "m_weekly_electronic",
                "start": {"dateTime": "2026-11-02T10:30:00+03:00"},
                "recurrence": ["RRULE:FREQ=WEEKLY"],
            },
            "m_monthly_fatura": {
                "id": "m_monthly_fatura",
                "start": {"dateTime": "2026-10-20T10:30:00+03:00"},
                "recurrence": ["RRULE:FREQ=MONTHLY;BYMONTHDAY=20"],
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
                "id": "m_daily_sleep_20261220",
                "recurringEventId": "m_daily_sleep",
                "summary": "sleep",
                "start": {"dateTime": "2026-12-20T01:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-20T09:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Yesterday weekly sport recurring instance -> delete single instance
            {
                "id": "m_weekly_sport_swim_20261220",
                "recurringEventId": "m_weekly_sport_swim",
                "summary": "swim shower bag",
                "location": "Yüzde Yüz Spor Merkezi",
                "start": {"dateTime": "2026-12-20T19:30:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-20T21:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Yesterday one-off sport event -> delete single event
            {
                "id": "single_past_sport_kosu",
                "summary": "Akşam koşu",
                "start": {"dateTime": "2026-12-20T20:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-20T20:45:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Friday weekday *Code (today is Monday -> occurs today!) -> delete stale Friday instance
            {
                "id": "m_weekday_code_20261218",
                "recurringEventId": "m_weekday_code",
                "summary": "*Code",
                "start": {"dateTime": "2026-12-18T14:30:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-18T16:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Friday detached/dragged routine ('elif' occurs on Monday too!) -> delete stale copy
            {
                "id": "detached_friday_elif",
                "summary": "elif",
                "start": {"dateTime": "2026-12-18T17:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-18T18:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Today's recurring elif (helps index 'elif' as active routine on Monday)
            {
                "id": "m_weekday_elif_20261221",
                "recurringEventId": "m_weekday_elif",
                "summary": "elif",
                "start": {"dateTime": "2026-12-21T12:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-21T18:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Friday weekly Turkcell my (not daily, does NOT occur today Monday) -> roll to today
            {
                "id": "m_weekly_turkcell_20261218",
                "recurringEventId": "m_weekly_turkcell",
                "summary": "Turkcell my",
                "start": {"dateTime": "2026-12-18T17:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-18T17:15:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Monday weekly electronic, glasses dragged back to Friday -> NO other Monday copy -> roll back to today!
            {
                "id": "m_weekly_electronic_20261221",
                "recurringEventId": "m_weekly_electronic",
                "summary": "electronic, glasses",
                "originalStartTime": {"dateTime": "2026-12-21T10:30:00+03:00", "timeZone": "Europe/Istanbul"},
                "start": {"dateTime": "2026-12-18T17:30:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-18T17:45:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Yesterday monthly fatura (not daily, does NOT occur today Monday) -> roll to today
            {
                "id": "m_monthly_fatura_20261220",
                "recurringEventId": "m_monthly_fatura",
                "summary": "fatura",
                "start": {"dateTime": "2026-12-20T10:30:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-20T10:30:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Past yearly all-day (not daily, does NOT occur today) -> roll to today
            {
                "id": "m_yearly_20261130",
                "recurringEventId": "m_yearly",
                "summary": "memorial",
                "start": {"date": "2026-11-30"},
                "end": {"date": "2026-12-01"},
            },
            # Past single all-day task -> roll to today so past has zero events
            {
                "id": "single_all_day",
                "summary": "Trip",
                "start": {"date": "2026-12-20"},
                "end": {"date": "2026-12-21"},
            },
            # Ambiguous recurring event whose master fails lookup -> fall back to roll to today
            {
                "id": "unknown_master_20261219",
                "recurringEventId": "missing_master_id",
                "summary": "Ambiguous reminder",
                "start": {"dateTime": "2026-12-19T11:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-19T11:30:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Monthly teeth anchor in upcoming days (only 1st of month -> NOT Dec 21!)
            {
                "id": "m_monthly_teeth_20270101",
                "recurringEventId": "m_monthly_teeth",
                "summary": "teeth",
                "start": {"dateTime": "2027-01-01T07:30:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2027-01-01T08:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Past single 'teeth' on Dec 20 -> roll to today (Dec 21)
            {
                "id": "single_past_teeth",
                "summary": "teeth",
                "start": {"dateTime": "2026-12-20T16:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-20T16:30:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Past single morning task (yesterday 07:30) -> shift to today + 6 days (2026-12-27)
            {
                "id": "single_past_morning_task",
                "summary": "Review tax",
                "start": {"dateTime": "2026-12-20T07:30:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-20T08:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Past cross-midnight single task -> roll to today 23:00 -> tomorrow 01:00
            {
                "id": "single_cross_midnight",
                "summary": "Night deploy",
                "start": {"dateTime": "2026-12-20T23:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-21T01:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Past daily all-day routine -> delete single instance
            {
                "id": "m_daily_all_day_20261220",
                "recurringEventId": "m_daily_charge",
                "summary": "REMEMBER",
                "start": {"date": "2026-12-20"},
                "end": {"date": "2026-12-21"},
            },
            # System birthday (non-default eventType) -> always untouched
            {
                "id": "bday_20261015",
                "eventType": "birthday",
                "recurringEventId": "bday_master",
                "summary": "Birthday",
                "start": {"date": "2026-10-15"},
                "end": {"date": "2026-10-16"},
            },
            # Today's daily sleep (01:00-09:00) -> untouched
            {
                "id": "m_daily_sleep_20261221",
                "recurringEventId": "m_daily_sleep",
                "summary": "sleep",
                "start": {"dateTime": "2026-12-21T01:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-21T09:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Today's morning backlog item (06:45) -> shift +6 days to 2026-12-27
            {
                "id": "today_morning_abb",
                "summary": "ABB",
                "start": {"dateTime": "2026-12-21T06:45:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-21T07:00:00+03:00", "timeZone": "Europe/Istanbul"},
            },
            # Today's 09:00 sharp single task -> stays on today
            {
                "id": "today_0900",
                "summary": "Morning standup",
                "start": {"dateTime": "2026-12-21T09:00:00+03:00", "timeZone": "Europe/Istanbul"},
                "end": {"dateTime": "2026-12-21T09:30:00+03:00", "timeZone": "Europe/Istanbul"},
            },
        ]

        backend = FakeCalendarBackend(events=events, masters=masters)
        engine = DailyRolloverEngine(
            backend=backend,
            request_delay_seconds=0,
            telemetry=self.telemetry,
        )

        # Dry run must make zero writes
        dry_report = engine.run(today=datetime.date(2026, 12, 21), dry_run=True)
        self.assertEqual(len(backend.deleted_instance_ids), 0)
        self.assertEqual(len(backend.deleted_single_ids), 0)
        self.assertEqual(len(backend.patched_events), 0)
        self.assertEqual(len(dry_report.deleted_daily_instances), 3)
        self.assertEqual(len(dry_report.deleted_sport_events), 2)
        self.assertEqual(len(dry_report.deleted_redundant_routines), 2)
        self.assertEqual(len(dry_report.rolled_to_today), 8)
        self.assertEqual(len(dry_report.shifted_morning_to_plus_6), 2)

        # Live run applies updates
        report = engine.run(today=datetime.date(2026, 12, 21), dry_run=False)
        self.assertEqual(
            set(backend.deleted_instance_ids),
            {
                "m_daily_charge_20261115",
                "m_daily_sleep_20261220",
                "m_daily_all_day_20261220",
                "m_weekly_sport_swim_20261220",
                "m_weekday_code_20261218",
            },
        )
        self.assertEqual(
            set(backend.deleted_single_ids),
            {"single_past_sport_kosu", "detached_friday_elif"},
        )
        self.assertEqual(report.skipped_non_default_type, 1)

        by_id = {ev["id"]: ev for ev in backend.events}
        self.assertEqual(by_id["m_weekly_turkcell_20261218"]["start"]["dateTime"], "2026-12-21T17:00:00+03:00")
        self.assertEqual(by_id["m_weekly_electronic_20261221"]["start"]["dateTime"], "2026-12-21T17:30:00+03:00")
        self.assertEqual(by_id["m_monthly_fatura_20261220"]["start"]["dateTime"], "2026-12-21T10:30:00+03:00")
        self.assertEqual(by_id["m_yearly_20261130"]["start"]["date"], "2026-12-21")
        self.assertEqual(by_id["single_all_day"]["start"]["date"], "2026-12-21")
        self.assertEqual(by_id["unknown_master_20261219"]["start"]["dateTime"], "2026-12-21T11:00:00+03:00")
        self.assertEqual(by_id["single_past_teeth"]["start"]["dateTime"], "2026-12-21T16:00:00+03:00")
        self.assertEqual(by_id["single_past_morning_task"]["start"]["dateTime"], "2026-12-27T07:30:00+03:00")
        self.assertEqual(by_id["single_cross_midnight"]["start"]["dateTime"], "2026-12-21T23:00:00+03:00")
        self.assertEqual(by_id["single_cross_midnight"]["end"]["dateTime"], "2026-12-22T01:00:00+03:00")
        self.assertEqual(by_id["today_morning_abb"]["start"]["dateTime"], "2026-12-27T06:45:00+03:00")
        self.assertEqual(by_id["today_0900"]["start"]["dateTime"], "2026-12-21T09:00:00+03:00")

        # Critical invariant: ZERO default events remain strictly before today_date!
        tz = ZoneInfo("Europe/Istanbul")
        past_remaining = [
            ev for ev in backend.events
            if ev.get("eventType", "default") == "default"
            and (
                datetime.datetime.fromisoformat(ev["start"]["dateTime"]).astimezone(tz).date()
                if "dateTime" in ev["start"]
                else datetime.date.fromisoformat(ev["start"]["date"])
            ) < datetime.date(2026, 12, 21)
        ]
        self.assertEqual(past_remaining, [])

        # Second run on the same day must be an idempotent no-op
        backend.deleted_instance_ids.clear()
        backend.deleted_single_ids.clear()
        backend.patched_events.clear()
        second_report = engine.run(today=datetime.date(2026, 12, 21), dry_run=False)
        self.assertEqual(len(second_report.deleted_daily_instances), 0)
        self.assertEqual(len(second_report.deleted_sport_events), 0)
        self.assertEqual(len(second_report.deleted_redundant_routines), 0)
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
