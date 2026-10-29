# Created by 11Hopem
# Copyright (c) 2026 11Hopem. All rights reserved.
# Licensed under 11Hopem Proprietary License.

import re
import datetime
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any


@dataclass
class CalendarEvent:
    uid: str
    summary: str
    start_time: datetime.datetime
    end_time: datetime.datetime
    source_calendar: str
    location: Optional[str] = None
    description: Optional[str] = None
    categories: List[str] = field(default_factory=list)
    is_all_day: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "uid": self.uid,
            "summary": self.summary,
            "start_time": self.start_time.isoformat(),
            "end_time": self.end_time.isoformat(),
            "source_calendar": self.source_calendar,
            "location": self.location,
            "description": self.description,
            "categories": self.categories,
            "is_all_day": self.is_all_day,
        }


class CalendarAggregator:
    """Aggregates and standardizes calendar events from iCal/ICS feeds and structured dictionaries."""

    def __init__(self):
        self.events: List[CalendarEvent] = []

    @staticmethod
    def parse_ics_datetime(value: str) -> datetime.datetime:
        """Parses iCalendar ISO / DTSTART strings (e.g., 20261029T140000Z or 20261029)."""
        clean = value.strip().rstrip("Z")
        # Handle parameterized tags like TZID=Europe/Istanbul:20261029T140000
        if ":" in clean:
            clean = clean.split(":")[-1]

        if "T" in clean:
            date_part, time_part = clean.split("T")
            year = int(date_part[0:4])
            month = int(date_part[4:6])
            day = int(date_part[6:8])
            hour = int(time_part[0:2])
            minute = int(time_part[2:4])
            second = int(time_part[4:6]) if len(time_part) >= 6 else 0
            return datetime.datetime(year, month, day, hour, minute, second)
        else:
            year = int(clean[0:4])
            month = int(clean[4:6])
            day = int(clean[6:8])
            return datetime.datetime(year, month, day, 0, 0, 0)

    def parse_ics_text(self, ics_content: str, source_name: str) -> List[CalendarEvent]:
        """Parses RFC 5545 VCALENDAR text into CalendarEvent objects."""
        parsed_events: List[CalendarEvent] = []
        raw_events = re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", ics_content, re.DOTALL)

        for block in raw_events:
            uid_match = re.search(r"UID:(.*?)(?:\r?\n|$)", block)
            summary_match = re.search(r"SUMMARY:(.*?)(?:\r?\n|$)", block)
            dtstart_match = re.search(r"DTSTART(?:;[^:]+)?:(.*?)(?:\r?\n|$)", block)
            dtend_match = re.search(r"DTEND(?:;[^:]+)?:(.*?)(?:\r?\n|$)", block)
            location_match = re.search(r"LOCATION:(.*?)(?:\r?\n|$)", block)
            desc_match = re.search(r"DESCRIPTION:(.*?)(?:\r?\n|$)", block)

            if not summary_match or not dtstart_match:
                continue

            summary = summary_match.group(1).strip()
            uid = uid_match.group(1).strip() if uid_match else f"{source_name}-{hash(summary + dtstart_match.group(1))}"
            start_str = dtstart_match.group(1).strip()
            start_dt = self.parse_ics_datetime(start_str)

            if dtend_match:
                end_dt = self.parse_ics_datetime(dtend_match.group(1).strip())
            else:
                end_dt = start_dt + datetime.timedelta(hours=1)

            location = location_match.group(1).strip() if location_match else None
            description = desc_match.group(1).strip() if desc_match else None
            is_all_day = "T" not in start_str

            event = CalendarEvent(
                uid=uid,
                summary=summary,
                start_time=start_dt,
                end_time=end_dt,
                source_calendar=source_name,
                location=location,
                description=description,
                is_all_day=is_all_day,
            )
            parsed_events.append(event)
            self.events.append(event)

        return parsed_events

    def add_event(self, event: CalendarEvent):
        """Adds a single event."""
        self.events.append(event)

    def get_events(self) -> List[CalendarEvent]:
        """Returns sorted list of all aggregated events."""
        return sorted(self.events, key=lambda e: e.start_time)
