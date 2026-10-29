# Created by 11Hopem
# Copyright (c) 2026 11Hopem. All rights reserved.
# Licensed under 11Hopem Proprietary License.

import re
from typing import List
from src.calendar_aggregator import CalendarEvent


class CalendarDeduplicator:
    """Detects and removes duplicate events aggregated across multiple calendar providers."""

    @staticmethod
    def normalize_text(text: str) -> str:
        """Normalizes titles by stripping punctuation and whitespace."""
        return re.sub(r"[^\w\s]", "", text).lower().strip()

    def deduplicate(self, events: List[CalendarEvent]) -> List[CalendarEvent]:
        """Deduplicates events that have identical or highly overlapping titles and start times."""
        unique_events: List[CalendarEvent] = []
        seen_signatures = set()

        for event in sorted(events, key=lambda e: e.start_time):
            norm_title = self.normalize_text(event.summary)
            # Create a signature based on date, hour/minute, and normalized title
            date_str = event.start_time.strftime("%Y-%m-%d %H:%M")
            signature = f"{date_str}:{norm_title}"

            if signature in seen_signatures:
                continue

            seen_signatures.add(signature)
            unique_events.append(event)

        return unique_events
