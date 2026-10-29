# Created by 11Hopem
# Copyright (c) 2026 11Hopem. All rights reserved.
# Licensed under 11Hopem Proprietary License.

import re
from typing import List, Dict
from src.calendar_aggregator import CalendarEvent


class EventCategorizer:
    """Categorizes calendar events and identifies AI automation & focus opportunities."""

    CATEGORY_PATTERNS = {
        "work": [r"\bwork\b", r"\bmeeting\b", r"\bsprint\b", r"\bstandup\b", r"\bintetra\b", r"\bjira\b", r"\binterview\b"],
        "tech_talks": [r"\btech\b", r"\bconference\b", r"\bmeetup\b", r"\bswiftui\b", r"\bapple\b", r"\bwwdc\b", r"\bpython\b", r"\bai\b"],
        "fitness_sports": [r"\bgym\b", r"\bspor\b", r"\bkoşu\b", r"\byüzme\b", r"\bbasket\b", r"\bağırlık\b", r"\bworkout\b"],
        "finance_bills": [r"\bfatura\b", r"\btaksit\b", r"\bborç\b", r"\bbank\b", r"\bbonus\b", r"\bmaximum\b", r"\bkart\b"],
        "city_events": [r"\bkonya\b", r"\bankara\b", r"\bistanbul\b", r"\btiyatro\b", r"\bsinema\b", r"\bkonser\b", r"\bfestival\b"],
    }

    def enrich_event(self, event: CalendarEvent) -> CalendarEvent:
        """Enriches an event with detected category tags."""
        text = f"{event.summary} {event.description or ''} {event.location or ''}".lower()
        detected: List[str] = []

        for category, patterns in self.CATEGORY_PATTERNS.items():
            for pat in patterns:
                if re.search(pat, text, re.IGNORECASE):
                    detected.append(category)
                    break

        if not detected:
            detected.append("personal_routine")

        event.categories = list(set(event.categories + detected))
        return event

    def enrich_all(self, events: List[CalendarEvent]) -> List[CalendarEvent]:
        """Enriches all events in the list."""
        return [self.enrich_event(e) for e in events]

    def get_category_breakdown(self, events: List[CalendarEvent]) -> Dict[str, int]:
        """Provides statistics on categorized events."""
        breakdown: Dict[str, int] = {}
        for event in events:
            for cat in event.categories:
                breakdown[cat] = breakdown.get(cat, 0) + 1
        return breakdown
