# Created by 11Hopem
# Copyright (c) 2026 11Hopem. All rights reserved.
# Licensed under 11Hopem Proprietary License.

import json
from pathlib import Path
from typing import List
from src.calendar_aggregator import CalendarEvent


class CalendarExporter:
    """Exports merged and unified calendars into standard iCalendar (.ics) and JSON format."""

    @staticmethod
    def format_ics_datetime(dt) -> str:
        return dt.strftime("%Y%m%dT%H%M%SZ")

    def export_to_ics(self, events: List[CalendarEvent], output_path: Path) -> Path:
        """Serializes events to standard iCal format."""
        output_path.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//11Hopem//Unified Calendar Engine v1.0//EN",
            "CALSCALE:GREGORIAN",
            "METHOD:PUBLISH",
            "X-WR-CALNAME:Unified Master Calendar",
        ]

        for ev in events:
            lines.append("BEGIN:VEVENT")
            lines.append(f"UID:{ev.uid}")
            lines.append(f"SUMMARY:{ev.summary}")
            if ev.is_all_day:
                lines.append(f"DTSTART;VALUE=DATE:{ev.start_time.strftime('%Y%m%d')}")
                lines.append(f"DTEND;VALUE=DATE:{ev.end_time.strftime('%Y%m%d')}")
            else:
                lines.append(f"DTSTART:{self.format_ics_datetime(ev.start_time)}")
                lines.append(f"DTEND:{self.format_ics_datetime(ev.end_time)}")

            if ev.location:
                lines.append(f"LOCATION:{ev.location}")
            if ev.description:
                lines.append(f"DESCRIPTION:{ev.description} [Source: {ev.source_calendar}]")
            if ev.categories:
                lines.append(f"CATEGORIES:{','.join(ev.categories)}")

            lines.append("END:VEVENT")

        lines.append("END:VCALENDAR")
        output_path.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
        return output_path

    def export_to_json(self, events: List[CalendarEvent], output_path: Path) -> Path:
        """Serializes events to structured JSON."""
        output_path.parent.mkdir(parents=True, exist_ok=True)
        data = [e.to_dict() for e in events]
        output_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return output_path
