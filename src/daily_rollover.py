# Created by 11Hopem
# Copyright (c) 2026 11Hopem. All rights reserved.
# Licensed under the 11Hopem Proprietary License.

import datetime
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol, Tuple
from zoneinfo import ZoneInfo

from src.telemetry import TelemetryLogger

DEFAULT_CALENDAR_ID = "umutocgdr@gmail.com"
DEFAULT_TIMEZONE = "Europe/Istanbul"
DEFAULT_MIN_LOOKBACK_DATE = datetime.date(2026, 11, 1)
DEFAULT_LOOKBACK_DAYS = 60
SLEEP_WINDOW_END_HOUR = 9
SLEEP_SHIFT_DAYS = 6
ALL_WEEKDAYS = {"MO", "TU", "WE", "TH", "FR", "SA", "SU"}


class CalendarBackend(Protocol):
    """Minimal protocol required by DailyRolloverEngine."""

    def list_raw_events(
        self,
        calendar_id: str,
        time_min: datetime.datetime,
        time_max: datetime.datetime,
        single_events: bool = True,
        page_size: int = 250,
    ) -> List[Dict[str, Any]]: ...

    def get_event(self, calendar_id: str, event_id: str) -> Dict[str, Any]: ...

    def patch_event_times(
        self,
        calendar_id: str,
        event_id: str,
        start_payload: Dict[str, Any],
        end_payload: Dict[str, Any],
    ) -> Dict[str, Any]: ...

    def delete_single_recurring_instance(
        self,
        calendar_id: str,
        instance_event: Dict[str, Any],
    ) -> bool: ...


@dataclass
class RolloverAction:
    action: str
    event_id: str
    summary: str
    old_start: str
    new_start: Optional[str] = None
    recurring_master_id: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "action": self.action,
            "event_id": self.event_id,
            "summary": self.summary,
            "old_start": self.old_start,
        }
        if self.new_start is not None:
            payload["new_start"] = self.new_start
        if self.recurring_master_id is not None:
            payload["recurring_master_id"] = self.recurring_master_id
        return payload


@dataclass
class RolloverReport:
    run_date: str
    lookback_start: str
    calendar_id: str
    dry_run: bool
    deleted_daily_instances: List[RolloverAction] = field(default_factory=list)
    rolled_to_today: List[RolloverAction] = field(default_factory=list)
    shifted_morning_to_plus_6: List[RolloverAction] = field(default_factory=list)
    skipped_non_daily_recurring: int = 0
    skipped_all_day: int = 0
    skipped_non_default_type: int = 0
    errors: List[Dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "run_date": self.run_date,
            "lookback_start": self.lookback_start,
            "calendar_id": self.calendar_id,
            "dry_run": self.dry_run,
            "counts": {
                "deleted_daily_instances": len(self.deleted_daily_instances),
                "rolled_to_today": len(self.rolled_to_today),
                "shifted_morning_to_plus_6": len(self.shifted_morning_to_plus_6),
                "skipped_non_daily_recurring": self.skipped_non_daily_recurring,
                "skipped_all_day": self.skipped_all_day,
                "skipped_non_default_type": self.skipped_non_default_type,
                "errors": len(self.errors),
            },
            "deleted_daily_instances": [a.to_dict() for a in self.deleted_daily_instances],
            "rolled_to_today": [a.to_dict() for a in self.rolled_to_today],
            "shifted_morning_to_plus_6": [a.to_dict() for a in self.shifted_morning_to_plus_6],
            "errors": self.errors,
        }


def is_true_daily_recurrence(recurrence: Optional[List[str]]) -> bool:
    """
    Return True only when the event repeats every single day (FREQ=DAILY, INTERVAL=1).

    Weekday-only (FREQ=WEEKLY;BYDAY=MO..FR), weekly, monthly, and yearly rules return False.
    """
    if not recurrence:
        return False

    for line in recurrence:
        upper = line.strip().upper()
        if upper.startswith("RRULE:"):
            rule_body = upper[len("RRULE:") :]
        elif "FREQ=" in upper and not upper.startswith(("EXDATE", "RDATE", "EXRULE")):
            rule_body = upper
        else:
            continue

        parts: Dict[str, str] = {}
        for token in rule_body.split(";"):
            if "=" in token:
                key, val = token.split("=", 1)
                parts[key.strip()] = val.strip()

        if parts.get("FREQ") != "DAILY":
            continue

        interval_str = parts.get("INTERVAL", "1")
        try:
            interval = int(interval_str)
        except ValueError:
            continue
        if interval != 1:
            continue

        byday = parts.get("BYDAY")
        if byday:
            days = {d.strip() for d in byday.split(",") if d.strip()}
            if not ALL_WEEKDAYS.issubset(days):
                continue

        return True

    return False


def parse_google_datetime(value: str, tz: ZoneInfo) -> datetime.datetime:
    """Parse an RFC3339 dateTime string and convert it to the target timezone."""
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=tz)
    return dt.astimezone(tz)


def build_shifted_times(
    event: Dict[str, Any],
    days_delta: int,
    tz: ZoneInfo,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Shift a timed Google Calendar event by an exact number of calendar days."""
    start_info = event["start"]
    end_info = event.get("end", {})

    start_dt = parse_google_datetime(start_info["dateTime"], tz)
    if "dateTime" in end_info:
        end_dt = parse_google_datetime(end_info["dateTime"], tz)
        duration = end_dt - start_dt
    else:
        duration = datetime.timedelta(minutes=30)

    target_date = start_dt.date() + datetime.timedelta(days=days_delta)
    new_start = datetime.datetime.combine(target_date, start_dt.time(), tzinfo=tz)
    new_end = new_start + duration

    start_tz = start_info.get("timeZone") or tz.key
    end_tz = end_info.get("timeZone") or start_tz

    return (
        {"dateTime": new_start.isoformat(), "timeZone": start_tz},
        {"dateTime": new_end.isoformat(), "timeZone": end_tz},
    )


class DailyRolloverEngine:
    """
    Automates daily Google Calendar task hygiene for the primary 'All' calendar:
      1. Deletes uncompleted past single instances of true daily (FREQ=DAILY) routines.
         Never deletes recurring series masters or performs bulk deletions.
      2. Moves leftover past non-recurring timed tasks to today (or today + 6 days if in 00:00-09:00).
      3. Shifts today's non-recurring timed tasks starting in [00:00, 09:00) forward by 6 days.
    """

    def __init__(
        self,
        backend: CalendarBackend,
        calendar_id: str = DEFAULT_CALENDAR_ID,
        timezone_name: str = DEFAULT_TIMEZONE,
        min_lookback_date: datetime.date = DEFAULT_MIN_LOOKBACK_DATE,
        lookback_days: int = DEFAULT_LOOKBACK_DAYS,
        request_delay_seconds: float = 0.08,
        telemetry: Optional[TelemetryLogger] = None,
    ):
        self.backend = backend
        self.calendar_id = calendar_id
        self.tz = ZoneInfo(timezone_name)
        self.min_lookback_date = min_lookback_date
        self.lookback_days = lookback_days
        self.request_delay_seconds = request_delay_seconds
        self.telemetry = telemetry or TelemetryLogger()
        self._master_cache: Dict[str, Dict[str, Any]] = {}

    def _get_master_cached(self, master_id: str) -> Dict[str, Any]:
        if master_id not in self._master_cache:
            self._master_cache[master_id] = self.backend.get_event(self.calendar_id, master_id)
        return self._master_cache[master_id]

    def _pause_between_writes(self) -> None:
        if self.request_delay_seconds > 0:
            time.sleep(self.request_delay_seconds)

    @staticmethod
    def _event_start_date(event: Dict[str, Any], tz: ZoneInfo) -> Optional[datetime.date]:
        start_info = event.get("start", {})
        if "dateTime" in start_info:
            return parse_google_datetime(start_info["dateTime"], tz).date()
        if "date" in start_info:
            return datetime.date.fromisoformat(start_info["date"])
        return None

    def run(
        self,
        today: Optional[datetime.date] = None,
        dry_run: bool = False,
    ) -> RolloverReport:
        """Execute past cleanup, past rollover, and today's 00:00-09:00 shift."""
        today_date = today or datetime.datetime.now(self.tz).date()
        lookback_start = max(
            self.min_lookback_date,
            today_date - datetime.timedelta(days=self.lookback_days),
        )

        past_start_dt = datetime.datetime.combine(lookback_start, datetime.time.min, tzinfo=self.tz)
        today_start_dt = datetime.datetime.combine(today_date, datetime.time.min, tzinfo=self.tz)
        tomorrow_start_dt = today_start_dt + datetime.timedelta(days=1)

        report = RolloverReport(
            run_date=today_date.isoformat(),
            lookback_start=lookback_start.isoformat(),
            calendar_id=self.calendar_id,
            dry_run=dry_run,
        )

        past_raw = self.backend.list_raw_events(
            calendar_id=self.calendar_id,
            time_min=past_start_dt,
            time_max=today_start_dt,
            single_events=True,
        )
        today_raw = self.backend.list_raw_events(
            calendar_id=self.calendar_id,
            time_min=today_start_dt,
            time_max=tomorrow_start_dt,
            single_events=True,
        )

        seen_past_ids = set()
        for event in past_raw:
            event_id = event.get("id", "")
            if not event_id or event_id in seen_past_ids:
                continue
            seen_past_ids.add(event_id)

            if event.get("status") == "cancelled":
                continue
            if event.get("eventType", "default") != "default":
                report.skipped_non_default_type += 1
                continue

            start_date = self._event_start_date(event, self.tz)
            if start_date is None or not (lookback_start <= start_date < today_date):
                continue

            self._process_past_event(event, start_date, today_date, dry_run, report)

        seen_today_ids = set()
        for event in today_raw:
            event_id = event.get("id", "")
            if not event_id or event_id in seen_today_ids:
                continue
            seen_today_ids.add(event_id)

            if event.get("status") == "cancelled":
                continue
            if event.get("eventType", "default") != "default":
                report.skipped_non_default_type += 1
                continue

            start_date = self._event_start_date(event, self.tz)
            if start_date != today_date:
                continue

            self._process_today_event(event, dry_run, report)

        self.telemetry.telemetry(
            "daily_rollover_completed",
            report.to_dict()["counts"] | {"dry_run": dry_run, "run_date": report.run_date},
        )
        return report

    def _process_past_event(
        self,
        event: Dict[str, Any],
        start_date: datetime.date,
        today_date: datetime.date,
        dry_run: bool,
        report: RolloverReport,
    ) -> None:
        event_id = event["id"]
        summary = event.get("summary", "Untitled Event")
        start_info = event.get("start", {})
        old_start_str = start_info.get("dateTime") or start_info.get("date", "")
        recurring_master_id = event.get("recurringEventId")

        if recurring_master_id:
            try:
                master = self._get_master_cached(recurring_master_id)
                is_daily = is_true_daily_recurrence(master.get("recurrence"))
            except Exception as exc:
                report.errors.append({"event_id": event_id, "summary": summary, "error": str(exc)})
                return

            if not is_daily:
                report.skipped_non_daily_recurring += 1
                return

            try:
                if not dry_run:
                    self.backend.delete_single_recurring_instance(self.calendar_id, event)
                    self._pause_between_writes()
                report.deleted_daily_instances.append(
                    RolloverAction(
                        action="delete_daily_instance",
                        event_id=event_id,
                        summary=summary,
                        old_start=old_start_str,
                        recurring_master_id=recurring_master_id,
                    )
                )
            except Exception as exc:
                report.errors.append({"event_id": event_id, "summary": summary, "error": str(exc)})
            return

        if "dateTime" not in start_info:
            report.skipped_all_day += 1
            return

        start_dt = parse_google_datetime(start_info["dateTime"], self.tz)
        days_to_today = (today_date - start_date).days
        is_morning_slot = start_dt.hour < SLEEP_WINDOW_END_HOUR
        total_shift = days_to_today + (SLEEP_SHIFT_DAYS if is_morning_slot else 0)

        new_start, new_end = build_shifted_times(event, total_shift, self.tz)
        try:
            if not dry_run:
                self.backend.patch_event_times(self.calendar_id, event_id, new_start, new_end)
                self._pause_between_writes()

            action_obj = RolloverAction(
                action="shift_morning_plus_6" if is_morning_slot else "roll_to_today",
                event_id=event_id,
                summary=summary,
                old_start=old_start_str,
                new_start=new_start["dateTime"],
            )
            if is_morning_slot:
                report.shifted_morning_to_plus_6.append(action_obj)
            else:
                report.rolled_to_today.append(action_obj)
        except Exception as exc:
            report.errors.append({"event_id": event_id, "summary": summary, "error": str(exc)})

    def _process_today_event(
        self,
        event: Dict[str, Any],
        dry_run: bool,
        report: RolloverReport,
    ) -> None:
        event_id = event["id"]
        summary = event.get("summary", "Untitled Event")
        start_info = event.get("start", {})

        if event.get("recurringEventId"):
            return
        if "dateTime" not in start_info:
            report.skipped_all_day += 1
            return

        start_dt = parse_google_datetime(start_info["dateTime"], self.tz)
        if not (0 <= start_dt.hour < SLEEP_WINDOW_END_HOUR):
            return

        new_start, new_end = build_shifted_times(event, SLEEP_SHIFT_DAYS, self.tz)
        try:
            if not dry_run:
                self.backend.patch_event_times(self.calendar_id, event_id, new_start, new_end)
                self._pause_between_writes()

            report.shifted_morning_to_plus_6.append(
                RolloverAction(
                    action="shift_morning_plus_6",
                    event_id=event_id,
                    summary=summary,
                    old_start=start_info["dateTime"],
                    new_start=new_start["dateTime"],
                )
            )
        except Exception as exc:
            report.errors.append({"event_id": event_id, "summary": summary, "error": str(exc)})
