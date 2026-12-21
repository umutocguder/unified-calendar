# Created by 11Hopem
# Copyright (c) 2026 11Hopem. All rights reserved.
# Licensed under the 11Hopem Proprietary License.

import datetime
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol, Set, Tuple
from zoneinfo import ZoneInfo

from src.telemetry import TelemetryLogger

DEFAULT_CALENDAR_ID = "umutocgdr@gmail.com"
DEFAULT_TIMEZONE = "Europe/Istanbul"
DEFAULT_MIN_LOOKBACK_DATE = datetime.date(2026, 1, 1)
DEFAULT_LOOKBACK_DAYS = 120
FUTURE_ROUTINE_LOOKAHEAD_DAYS = 8
SLEEP_WINDOW_END_HOUR = 9
SLEEP_SHIFT_DAYS = 6
ALL_WEEKDAYS = {"MO", "TU", "WE", "TH", "FR", "SA", "SU"}
WEEKDAY_CODE_TO_INT = {
    "MO": 0,
    "TU": 1,
    "WE": 2,
    "TH": 3,
    "FR": 4,
    "SA": 5,
    "SU": 6,
}

SPORT_PRIMARY_REGEX = re.compile(
    r"\b("
    r"spor|sport|sports|gym|fitness|koşu|kosu|yüzme|yuzme|swim|swimming|"
    r"mobility|workout|antrenman|egzersiz|pilates|kardiyo|cardio|"
    r"ağırlık|agirlik|basket|basketbol|futbol|tenis|halı\s*saha|hali\s*saha|"
    r"running|stretching|soğuma|soguma"
    r")\b"
)
SPORT_WARMUP_REGEX = re.compile(r"\b(ısınma|isinma)\b")
SPORT_WORKOUT_MODIFIER_REGEX = re.compile(r"\b(soğuma|soguma|push|pull|legs|shower\s*bag)\b")
SPORT_LOCATION_REGEX = re.compile(r"\b(spor|gym|fitness|havuz|yüzme|yuzme|pilates)\b")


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

    def delete_single_non_recurring_event(
        self,
        calendar_id: str,
        single_event: Dict[str, Any],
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
    deleted_sport_events: List[RolloverAction] = field(default_factory=list)
    deleted_redundant_routines: List[RolloverAction] = field(default_factory=list)
    rolled_to_today: List[RolloverAction] = field(default_factory=list)
    shifted_morning_to_plus_6: List[RolloverAction] = field(default_factory=list)
    skipped_next_day_routine: int = 0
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
                "deleted_sport_events": len(self.deleted_sport_events),
                "deleted_redundant_routines": len(self.deleted_redundant_routines),
                "rolled_to_today": len(self.rolled_to_today),
                "shifted_morning_to_plus_6": len(self.shifted_morning_to_plus_6),
                "skipped_next_day_routine": self.skipped_next_day_routine,
                "skipped_all_day": self.skipped_all_day,
                "skipped_non_default_type": self.skipped_non_default_type,
                "errors": len(self.errors),
            },
            "deleted_daily_instances": [a.to_dict() for a in self.deleted_daily_instances],
            "deleted_sport_events": [a.to_dict() for a in self.deleted_sport_events],
            "deleted_redundant_routines": [a.to_dict() for a in self.deleted_redundant_routines],
            "rolled_to_today": [a.to_dict() for a in self.rolled_to_today],
            "shifted_morning_to_plus_6": [a.to_dict() for a in self.shifted_morning_to_plus_6],
            "errors": self.errors,
        }


def normalize_text_tr(value: Optional[str]) -> str:
    """Lowercase text with Turkish dotted/dotless I normalization and collapsed whitespace."""
    if not value:
        return ""
    lowered = value.replace("İ", "i").replace("I", "ı").lower()
    return " ".join(lowered.split())


def is_sport_event(event: Dict[str, Any]) -> bool:
    """
    Detect whether an event is sport/fitness related from its summary, location, or description.

    Avoids false positives on home-heating checklists (e.g. 'ısınma' without workout terms)
    and software git terms ('git push' / 'pull request').
    """
    location_text = normalize_text_tr(event.get("location"))
    if location_text and SPORT_LOCATION_REGEX.search(location_text):
        return True

    combined = " ".join(
        part
        for part in (
            normalize_text_tr(event.get("summary")),
            normalize_text_tr(event.get("description")),
            location_text,
        )
        if part
    )
    if not combined:
        return False

    if SPORT_PRIMARY_REGEX.search(combined):
        return True

    if SPORT_WARMUP_REGEX.search(combined) and SPORT_WORKOUT_MODIFIER_REGEX.search(combined):
        return True

    return False


def _parse_rrule_parts(recurrence: Optional[List[str]]) -> List[Dict[str, str]]:
    """Extract key/value dictionaries from RRULE lines in a Google recurrence list."""
    rules: List[Dict[str, str]] = []
    if not recurrence:
        return rules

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
        if parts:
            rules.append(parts)
    return rules


def is_true_daily_recurrence(recurrence: Optional[List[str]]) -> bool:
    """
    Return True only when the event repeats every single day (FREQ=DAILY, INTERVAL=1).

    Weekday-only (FREQ=WEEKLY;BYDAY=MO..FR), weekly, monthly, and yearly rules return False.
    """
    for parts in _parse_rrule_parts(recurrence):
        if parts.get("FREQ") != "DAILY":
            continue

        try:
            interval = int(parts.get("INTERVAL", "1"))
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


def _event_start_date(event: Dict[str, Any], tz: ZoneInfo) -> Optional[datetime.date]:
    start_info = event.get("start", {})
    if "dateTime" in start_info:
        return parse_google_datetime(start_info["dateTime"], tz).date()
    if "date" in start_info:
        return datetime.date.fromisoformat(start_info["date"])
    return None


def _parse_until_date(until_raw: str, tz: ZoneInfo) -> Optional[datetime.date]:
    clean = until_raw.strip().upper()
    try:
        if clean.endswith("Z") and "T" in clean:
            dt = datetime.datetime.strptime(clean, "%Y%m%dT%H%M%SZ").replace(
                tzinfo=datetime.timezone.utc
            )
            return dt.astimezone(tz).date()
        if "T" in clean:
            dt = datetime.datetime.strptime(clean, "%Y%m%dT%H%M%S").replace(tzinfo=tz)
            return dt.date()
        return datetime.datetime.strptime(clean, "%Y%m%d").date()
    except ValueError:
        return None


def master_occurs_on_date(
    master_event: Dict[str, Any],
    target_date: datetime.date,
    tz: ZoneInfo,
) -> bool:
    """Evaluate whether a recurring master's RRULE generates an occurrence on target_date."""
    master_start_date = _event_start_date(master_event, tz)
    if master_start_date is not None and target_date < master_start_date:
        return False

    rules = _parse_rrule_parts(master_event.get("recurrence"))
    if not rules:
        return False

    for parts in rules:
        until_raw = parts.get("UNTIL")
        if until_raw:
            until_date = _parse_until_date(until_raw, tz)
            if until_date is not None and target_date > until_date:
                continue

        try:
            interval = int(parts.get("INTERVAL", "1"))
        except ValueError:
            continue
        if interval < 1:
            continue

        freq = parts.get("FREQ")
        if freq == "DAILY":
            if master_start_date is not None and interval > 1:
                if (target_date - master_start_date).days % interval != 0:
                    continue
            byday = parts.get("BYDAY")
            if byday:
                allowed = {
                    WEEKDAY_CODE_TO_INT[d.strip()]
                    for d in byday.split(",")
                    if d.strip() in WEEKDAY_CODE_TO_INT
                }
                if target_date.weekday() not in allowed:
                    continue
            return True

        if freq == "WEEKLY":
            if interval != 1:
                if master_start_date is None:
                    continue
                delta_weeks = (target_date - master_start_date).days // 7
                if delta_weeks % interval != 0:
                    continue
            byday = parts.get("BYDAY")
            if byday:
                allowed = {
                    WEEKDAY_CODE_TO_INT[d.strip()]
                    for d in byday.split(",")
                    if d.strip() in WEEKDAY_CODE_TO_INT
                }
            elif master_start_date is not None:
                allowed = {master_start_date.weekday()}
            else:
                continue
            if target_date.weekday() in allowed:
                return True

        if freq == "MONTHLY" and interval == 1:
            bymonthday = parts.get("BYMONTHDAY")
            if bymonthday:
                try:
                    days = {int(d.strip()) for d in bymonthday.split(",") if d.strip()}
                except ValueError:
                    continue
                if target_date.day in days:
                    return True
            elif master_start_date is not None and target_date.day == master_start_date.day:
                return True

        if freq == "YEARLY" and interval == 1 and master_start_date is not None:
            if (target_date.month, target_date.day) == (
                master_start_date.month,
                master_start_date.day,
            ):
                return True

    return False


def build_shifted_times(
    event: Dict[str, Any],
    days_delta: int,
    tz: ZoneInfo,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Shift a timed or all-day Google Calendar event by an exact number of calendar days."""
    start_info = event["start"]
    end_info = event.get("end", {})

    if "dateTime" not in start_info:
        start_date = datetime.date.fromisoformat(start_info["date"])
        if "date" in end_info:
            end_date = datetime.date.fromisoformat(end_info["date"])
            duration_days = max(1, (end_date - start_date).days)
        else:
            duration_days = 1
        new_start_date = start_date + datetime.timedelta(days=days_delta)
        new_end_date = new_start_date + datetime.timedelta(days=duration_days)
        return (
            {"date": new_start_date.isoformat()},
            {"date": new_end_date.isoformat()},
        )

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
    Automates daily Google Calendar task hygiene for the primary 'All' calendar so zero
    default events ever remain in the past:
      1. Deletes past sport-related events/occurrences without carrying them over.
      2. Deletes uncompleted past single instances of true daily (FREQ=DAILY) routines.
         Never deletes recurring series masters or performs bulk deletions.
      3. Deletes past occurrences (or moved/detached copies) of any routine that already
         occurs on the next day or today, preventing duplicates on today while keeping the past empty.
      4. Moves all other past events (single, non-daily recurring occurrences such as weekly/monthly,
         all-day tasks, or ambiguous events) to today (or today + 6 days if timed in 00:00-09:00).
      5. Shifts today's non-recurring timed tasks starting in [00:00, 09:00) forward by 6 days
         (unless they are moved/detached copies of a routine that occurs tomorrow).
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

    def _build_routine_index(
        self,
        all_events: List[Dict[str, Any]],
        report: RolloverReport,
    ) -> Tuple[Dict[Tuple[str, datetime.date], Set[str]], Dict[str, List[Dict[str, Any]]]]:
        """
        Index recurring instances and their master series by normalized summary.

        This lets the engine recognize detached/dragged copies of recurring routines.
        """
        instances_by_summary_date: Dict[Tuple[str, datetime.date], Set[str]] = {}
        masters_by_summary: Dict[str, List[Dict[str, Any]]] = {}
        seen_master_summary: Set[Tuple[str, str]] = set()

        for event in all_events:
            if event.get("status") == "cancelled":
                continue
            if event.get("eventType", "default") != "default":
                continue
            master_id = event.get("recurringEventId")
            if not master_id:
                continue

            norm_summary = normalize_text_tr(event.get("summary"))
            if not norm_summary:
                continue

            ev_date = _event_start_date(event, self.tz)
            ev_id = event.get("id")
            if ev_date is not None and ev_id:
                instances_by_summary_date.setdefault((norm_summary, ev_date), set()).add(ev_id)

            if (norm_summary, master_id) not in seen_master_summary:
                seen_master_summary.add((norm_summary, master_id))
                try:
                    master = self._get_master_cached(master_id)
                    masters_by_summary.setdefault(norm_summary, []).append(master)
                except Exception as exc:
                    report.errors.append(
                        {
                            "event_id": master_id,
                            "summary": event.get("summary", "Untitled Event"),
                            "error": str(exc),
                        }
                    )

        return instances_by_summary_date, masters_by_summary

    def _routine_occurs_on_any_date(
        self,
        summary: str,
        target_dates: List[datetime.date],
        instances_by_summary_date: Dict[Tuple[str, datetime.date], Set[str]],
        masters_by_summary: Dict[str, List[Dict[str, Any]]],
        exclude_event_id: Optional[str] = None,
        original_start_date: Optional[datetime.date] = None,
    ) -> bool:
        """Return True if a routine matching summary has another occurrence on any target_date."""
        norm_summary = normalize_text_tr(summary)
        if not norm_summary:
            return False

        for target_date in target_dates:
            other_ids = instances_by_summary_date.get((norm_summary, target_date), set())
            if any(eid != exclude_event_id for eid in other_ids):
                return True

        for master in masters_by_summary.get(norm_summary, []):
            for target_date in target_dates:
                if original_start_date is not None and target_date == original_start_date:
                    continue
                if master_occurs_on_date(master, target_date, self.tz):
                    return True

        return False

    def _delete_single_event_safely(
        self,
        event: Dict[str, Any],
        action_name: str,
        report: RolloverReport,
        target_list: List[RolloverAction],
    ) -> None:
        event_id = event["id"]
        summary = event.get("summary", "Untitled Event")
        start_info = event.get("start", {})
        old_start_str = start_info.get("dateTime") or start_info.get("date", "")
        recurring_master_id = event.get("recurringEventId")

        try:
            if recurring_master_id:
                self.backend.delete_single_recurring_instance(self.calendar_id, event)
            else:
                self.backend.delete_single_non_recurring_event(self.calendar_id, event)
            self._pause_between_writes()
            target_list.append(
                RolloverAction(
                    action=action_name,
                    event_id=event_id,
                    summary=summary,
                    old_start=old_start_str,
                    recurring_master_id=recurring_master_id,
                )
            )
        except Exception as exc:
            report.errors.append({"event_id": event_id, "summary": summary, "error": str(exc)})

    def run(
        self,
        today: Optional[datetime.date] = None,
        dry_run: bool = False,
    ) -> RolloverReport:
        """Execute past cleanup, sport cleanup, past rollover, and today's 00:00-09:00 shift."""
        today_date = today or datetime.datetime.now(self.tz).date()
        lookback_start = max(
            self.min_lookback_date,
            today_date - datetime.timedelta(days=self.lookback_days),
        )

        past_start_dt = datetime.datetime.combine(lookback_start, datetime.time.min, tzinfo=self.tz)
        today_start_dt = datetime.datetime.combine(today_date, datetime.time.min, tzinfo=self.tz)
        tomorrow_start_dt = today_start_dt + datetime.timedelta(days=1)
        future_lookahead_dt = today_start_dt + datetime.timedelta(days=FUTURE_ROUTINE_LOOKAHEAD_DAYS)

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
        upcoming_raw = self.backend.list_raw_events(
            calendar_id=self.calendar_id,
            time_min=tomorrow_start_dt,
            time_max=future_lookahead_dt,
            single_events=True,
        )

        dates_by_summary, masters_by_summary = self._build_routine_index(
            past_raw + today_raw + upcoming_raw,
            report,
        )

        seen_past_ids: Set[str] = set()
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

            start_date = _event_start_date(event, self.tz)
            if start_date is None or not (lookback_start <= start_date < today_date):
                continue

            self._process_past_event(
                event=event,
                start_date=start_date,
                today_date=today_date,
                dry_run=dry_run,
                report=report,
                instances_by_summary_date=dates_by_summary,
                masters_by_summary=masters_by_summary,
            )

        seen_today_ids: Set[str] = set()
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

            start_date = _event_start_date(event, self.tz)
            if start_date != today_date:
                continue

            self._process_today_event(
                event=event,
                today_date=today_date,
                dry_run=dry_run,
                report=report,
                instances_by_summary_date=dates_by_summary,
                masters_by_summary=masters_by_summary,
            )

        self.telemetry.telemetry(
            "daily_rollover_completed",
            report.to_dict()["counts"] | {"dry_run": dry_run, "run_date": report.run_date},
        )
        return report

    def _record_or_delete(
        self,
        event: Dict[str, Any],
        action_name: str,
        dry_run: bool,
        report: RolloverReport,
        target_list: List[RolloverAction],
    ) -> None:
        if dry_run:
            start_info = event.get("start", {})
            target_list.append(
                RolloverAction(
                    action=action_name,
                    event_id=event["id"],
                    summary=event.get("summary", "Untitled Event"),
                    old_start=start_info.get("dateTime") or start_info.get("date", ""),
                    recurring_master_id=event.get("recurringEventId"),
                )
            )
            return
        self._delete_single_event_safely(
            event=event,
            action_name=action_name,
            report=report,
            target_list=target_list,
        )

    def _process_past_event(
        self,
        event: Dict[str, Any],
        start_date: datetime.date,
        today_date: datetime.date,
        dry_run: bool,
        report: RolloverReport,
        instances_by_summary_date: Dict[Tuple[str, datetime.date], Set[str]],
        masters_by_summary: Dict[str, List[Dict[str, Any]]],
    ) -> None:
        event_id = event["id"]
        summary = event.get("summary", "Untitled Event")
        start_info = event.get("start", {})
        old_start_str = start_info.get("dateTime") or start_info.get("date", "")
        recurring_master_id = event.get("recurringEventId")
        is_timed = "dateTime" in start_info

        # 1. Past sport events/occurrences are deleted directly without carrying over.
        if is_sport_event(event) and (is_timed or recurring_master_id):
            self._record_or_delete(
                event=event,
                action_name="delete_sport_event",
                dry_run=dry_run,
                report=report,
                target_list=report.deleted_sport_events,
            )
            return

        next_day = start_date + datetime.timedelta(days=1)
        check_dates = [next_day] if next_day == today_date else [next_day, today_date]

        if recurring_master_id:
            try:
                master = self._get_master_cached(recurring_master_id)
                is_daily = is_true_daily_recurrence(master.get("recurrence"))
            except Exception:
                # Uncertain/unreadable master: fall back to moving to today rather than leaving in past.
                master = None
                is_daily = False

            # 2. True daily routines: delete past uncompleted single instance.
            if is_daily:
                self._record_or_delete(
                    event=event,
                    action_name="delete_daily_instance",
                    dry_run=dry_run,
                    report=report,
                    target_list=report.deleted_daily_instances,
                )
                return

            # 3. Non-daily routine that has another separate occurrence on next_day or today:
            # delete the stale past instance so the past stays empty without duplicating today.
            orig_info = event.get("originalStartTime") or {}
            orig_date = _event_start_date({"start": orig_info}, self.tz) if orig_info else None
            if master is not None and any(
                (
                    any(
                        eid != event_id
                        for eid in instances_by_summary_date.get((normalize_text_tr(summary), d), ())
                    )
                    or (orig_date != d and master_occurs_on_date(master, d, self.tz))
                )
                for d in check_dates
            ):
                self._record_or_delete(
                    event=event,
                    action_name="delete_redundant_routine",
                    dry_run=dry_run,
                    report=report,
                    target_list=report.deleted_redundant_routines,
                )
                return
        else:
            # Detached/dragged copy of a routine that already occurs on next_day or today:
            # delete the stale past copy so the past stays empty without duplicating today.
            if self._routine_occurs_on_any_date(
                summary=summary,
                target_dates=check_dates,
                instances_by_summary_date=instances_by_summary_date,
                masters_by_summary=masters_by_summary,
                exclude_event_id=event_id,
            ):
                self._record_or_delete(
                    event=event,
                    action_name="delete_redundant_routine",
                    dry_run=dry_run,
                    report=report,
                    target_list=report.deleted_redundant_routines,
                )
                return

        # 4. All remaining past events (non-daily recurring occurrences, single tasks,
        # past all-day tasks, or ambiguous items) roll forward to today (or +6 days if 00:00-09:00).
        days_to_today = (today_date - start_date).days
        is_morning_slot = False
        if is_timed:
            start_dt = parse_google_datetime(start_info["dateTime"], self.tz)
            is_morning_slot = start_dt.hour < SLEEP_WINDOW_END_HOUR
        total_shift = days_to_today + (SLEEP_SHIFT_DAYS if is_morning_slot else 0)

        new_start, new_end = build_shifted_times(event, total_shift, self.tz)
        try:
            if not dry_run:
                self.backend.patch_event_times(self.calendar_id, event_id, new_start, new_end)
                self._pause_between_writes()

            new_start_val = new_start.get("dateTime") or new_start.get("date", "")
            action_obj = RolloverAction(
                action="shift_morning_plus_6" if is_morning_slot else "roll_to_today",
                event_id=event_id,
                summary=summary,
                old_start=old_start_str,
                new_start=new_start_val,
                recurring_master_id=recurring_master_id,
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
        today_date: datetime.date,
        dry_run: bool,
        report: RolloverReport,
        instances_by_summary_date: Dict[Tuple[str, datetime.date], Set[str]],
        masters_by_summary: Dict[str, List[Dict[str, Any]]],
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

        tomorrow = today_date + datetime.timedelta(days=1)
        if self._routine_occurs_on_any_date(
            summary=summary,
            target_dates=[tomorrow],
            instances_by_summary_date=instances_by_summary_date,
            masters_by_summary=masters_by_summary,
            exclude_event_id=event_id,
        ):
            report.skipped_next_day_routine += 1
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
