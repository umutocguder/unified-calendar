# Created by 11Hopem
# Copyright (c) 2026 11Hopem. All rights reserved.
# Licensed under 11Hopem Proprietary License.

import argparse
import json
import sys
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.calendar_aggregator import CalendarAggregator
from src.deduplicator import CalendarDeduplicator
from src.conflict_detector import ConflictDetector
from src.event_categorizer import EventCategorizer
from src.exporter import CalendarExporter


def run_sync(config_file: Path) -> dict:
    """Runs full calendar synchronization and merge pipeline."""
    if not config_file.exists():
        config_file = PROJECT_ROOT / "config" / "calendars.example.json"

    with open(config_file, "r", encoding="utf-8") as f:
        config = json.load(f)

    aggregator = CalendarAggregator()

    # Process calendars
    for cal in config.get("calendars", []):
        if not cal.get("enabled", True):
            continue
        cal_path = cal.get("path")
        if cal_path:
            full_path = PROJECT_ROOT / cal_path
            if full_path.exists():
                aggregator.parse_ics_text(full_path.read_text(encoding="utf-8"), cal.get("name", "Unknown"))

    events = aggregator.get_events()

    # Deduplicate
    deduplicator = CalendarDeduplicator()
    unique_events = deduplicator.deduplicate(events)

    # Categorize
    categorizer = EventCategorizer()
    enriched_events = categorizer.enrich_all(unique_events)

    # Detect conflicts
    conflict_detector = ConflictDetector()
    conflicts = conflict_detector.find_conflicts(enriched_events)

    # Export
    exporter = CalendarExporter()
    output_ics = PROJECT_ROOT / config.get("export_settings", {}).get("output_ics", "data/unified_master.ics")
    output_json = PROJECT_ROOT / config.get("export_settings", {}).get("output_json", "data/unified_master.json")

    exporter.export_to_ics(enriched_events, output_ics)
    exporter.export_to_json(enriched_events, output_json)

    stats = {
        "raw_events_count": len(events),
        "unique_events_count": len(enriched_events),
        "conflicts_count": len(conflicts),
        "categories": categorizer.get_category_breakdown(enriched_events),
        "output_ics": str(output_ics),
        "output_json": str(output_json),
    }

    print(json.dumps(stats, indent=2))
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Unified Calendar Aggregator")
    parser.add_argument(
        "--config",
        type=Path,
        default=PROJECT_ROOT / "config" / "calendars.json",
        help="Path to calendars config file",
    )
    args = parser.parse_args()
    run_sync(args.config)
