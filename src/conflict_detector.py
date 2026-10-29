# Created by 11Hopem
# Copyright (c) 2026 11Hopem. All rights reserved.
# Licensed under 11Hopem Proprietary License.

from dataclasses import dataclass
from typing import List, Tuple
from src.calendar_aggregator import CalendarEvent


@dataclass
class ScheduleConflict:
    event_a: CalendarEvent
    event_b: CalendarEvent
    overlap_duration_minutes: int

    def description(self) -> str:
        return (
            f"Conflict between '{self.event_a.summary}' ({self.event_a.source_calendar}) and "
            f"'{self.event_b.summary}' ({self.event_b.source_calendar}) for {self.overlap_duration_minutes} minutes."
        )


class ConflictDetector:
    """Finds overlapping schedule conflicts across multiple calendars."""

    def find_conflicts(self, events: List[CalendarEvent]) -> List[ScheduleConflict]:
        """Detects overlapping non-all-day events."""
        conflicts: List[ScheduleConflict] = []
        # Filter non-all-day events and sort by start_time
        timed_events = [e for e in events if not e.is_all_day]
        sorted_events = sorted(timed_events, key=lambda e: e.start_time)

        for i in range(len(sorted_events)):
            for j in range(i + 1, len(sorted_events)):
                ev1 = sorted_events[i]
                ev2 = sorted_events[j]

                # Since they are sorted, if ev2 starts after or when ev1 ends, no overlap with ev1
                if ev2.start_time >= ev1.end_time:
                    break

                # Overlap exists
                overlap_start = max(ev1.start_time, ev2.start_time)
                overlap_end = min(ev1.end_time, ev2.end_time)
                overlap_mins = int((overlap_end - overlap_start).total_seconds() / 60)

                if overlap_mins > 0:
                    conflicts.append(ScheduleConflict(event_a=ev1, event_b=ev2, overlap_duration_minutes=overlap_mins))

        return conflicts
