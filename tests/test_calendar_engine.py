# Created by 11Hopem
# Copyright (c) 2026 11Hopem. All rights reserved.
# Licensed under 11Hopem Proprietary License.

import unittest
import datetime
from pathlib import Path
import sys

# Ensure src is importable
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.calendar_aggregator import CalendarAggregator, CalendarEvent
from src.deduplicator import CalendarDeduplicator
from src.conflict_detector import ConflictDetector
from src.event_categorizer import EventCategorizer
from src.exporter import CalendarExporter


SAMPLE_ICS = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Test//EN
BEGIN:VEVENT
UID:event-1@example.com
DTSTART:20261029T100000Z
DTEND:20261029T110000Z
SUMMARY:Sprint Planning Meeting
LOCATION:Office Ankara
DESCRIPTION:Weekly sprint planning meeting
END:VEVENT
BEGIN:VEVENT
UID:event-2@example.com
DTSTART:20261029T103000Z
DTEND:20261029T113000Z
SUMMARY:SwiftUI Tech Meetup & AI Talk
LOCATION:Online
DESCRIPTION:Conference discussion on Swift & AI
END:VEVENT
BEGIN:VEVENT
UID:event-3@example.com
DTSTART:20261029T180000Z
DTEND:20261029T193000Z
SUMMARY:Gym & Spor Antrenmanı
LOCATION:Fit Center
DESCRIPTION:Ağırlık ve yüzme
END:VEVENT
END:VCALENDAR"""


class TestCalendarEngine(unittest.TestCase):
    def setUp(self):
        self.aggregator = CalendarAggregator()

    def test_ics_parsing(self):
        """Test parsing RFC 5545 ICS string into CalendarEvent objects."""
        events = self.aggregator.parse_ics_text(SAMPLE_ICS, "Test Cal")
        self.assertEqual(len(events), 3)
        self.assertEqual(events[0].summary, "Sprint Planning Meeting")
        self.assertEqual(events[0].location, "Office Ankara")
        self.assertEqual(events[0].start_time.hour, 10)

    def test_deduplication(self):
        """Test deduplicating events with identical summaries and start times."""
        events = self.aggregator.parse_ics_text(SAMPLE_ICS, "Source A")
        # Add identical event from Source B
        duplicate_event = CalendarEvent(
            uid="dup-1",
            summary="Sprint Planning Meeting",
            start_time=datetime.datetime(2026, 10, 29, 10, 0, 0),
            end_time=datetime.datetime(2026, 10, 29, 11, 0, 0),
            source_calendar="Source B",
        )
        events.append(duplicate_event)
        self.assertEqual(len(events), 4)

        deduplicator = CalendarDeduplicator()
        unique = deduplicator.deduplicate(events)
        self.assertEqual(len(unique), 3)

    def test_conflict_detection(self):
        """Test detecting schedule conflict between overlapping events."""
        events = self.aggregator.parse_ics_text(SAMPLE_ICS, "Source A")
        detector = ConflictDetector()
        conflicts = detector.find_conflicts(events)

        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0].overlap_duration_minutes, 30)
        self.assertIn("Sprint Planning Meeting", conflicts[0].description())
        self.assertIn("SwiftUI Tech Meetup & AI Talk", conflicts[0].description())

    def test_event_categorization(self):
        """Test tagging events into categories based on keywords."""
        events = self.aggregator.parse_ics_text(SAMPLE_ICS, "Source A")
        categorizer = EventCategorizer()
        enriched = categorizer.enrich_all(events)

        # Event 1: Work
        self.assertIn("work", enriched[0].categories)
        # Event 2: Tech Talks
        self.assertIn("tech_talks", enriched[1].categories)
        # Event 3: Fitness & Sports
        self.assertIn("fitness_sports", enriched[2].categories)

    def test_export_ics_and_json(self):
        """Test exporting merged events to .ics and .json files."""
        events = self.aggregator.parse_ics_text(SAMPLE_ICS, "Source A")
        exporter = CalendarExporter()
        test_dir = PROJECT_ROOT / "data" / "test_output"

        ics_out = exporter.export_to_ics(events, test_dir / "test.ics")
        json_out = exporter.export_to_json(events, test_dir / "test.json")

        self.assertTrue(ics_out.exists())
        self.assertTrue(json_out.exists())
        self.assertIn("BEGIN:VCALENDAR", ics_out.read_text(encoding="utf-8"))
        self.assertIn("Sprint Planning Meeting", json_out.read_text(encoding="utf-8"))

        # Cleanup
        ics_out.unlink()
        json_out.unlink()
        test_dir.rmdir()


if __name__ == "__main__":
    unittest.main()
