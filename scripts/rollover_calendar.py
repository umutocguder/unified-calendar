# Created by 11Hopem
# Copyright (c) 2026 11Hopem. All rights reserved.
# Licensed under the 11Hopem Proprietary License.

import argparse
import datetime
import json
import os
import sys
from pathlib import Path
from typing import Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.daily_rollover import (
    DEFAULT_CALENDAR_ID,
    DEFAULT_MIN_LOOKBACK_DATE,
    DEFAULT_TIMEZONE,
    DailyRolloverEngine,
)
from src.google_calendar_client import GoogleCalendarClient
from src.telemetry import TelemetryLogger


def _materialize_env_secret(env_var: str, target_path: Path) -> None:
    """Write a JSON credential/token from an environment variable if present."""
    raw = os.getenv(env_var, "").strip()
    if not raw:
        return
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(raw, encoding="utf-8")
    try:
        os.chmod(target_path, 0o600)
    except OSError:
        pass


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Daily rollover for unfinished tasks and 00:00-09:00 backlog events."
    )
    parser.add_argument(
        "--calendar-id",
        default=DEFAULT_CALENDAR_ID,
        help="Target Google Calendar ID (default: umutocgdr@gmail.com)",
    )
    parser.add_argument(
        "--timezone",
        default=DEFAULT_TIMEZONE,
        help="Target IANA timezone (default: Europe/Istanbul)",
    )
    parser.add_argument(
        "--date",
        type=datetime.date.fromisoformat,
        default=None,
        help="Override today's date (YYYY-MM-DD) for testing/dry-run",
    )
    parser.add_argument(
        "--min-lookback",
        type=datetime.date.fromisoformat,
        default=DEFAULT_MIN_LOOKBACK_DATE,
        help="Earliest past date to inspect (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview planned deletions and moves without modifying Google Calendar",
    )
    parser.add_argument(
        "--credentials",
        type=Path,
        default=PROJECT_ROOT / "config" / "credentials.json",
        help="Path to Google OAuth credentials.json",
    )
    parser.add_argument(
        "--token",
        type=Path,
        default=PROJECT_ROOT / "data" / "token.json",
        help="Path to cached Google OAuth token.json",
    )
    args = parser.parse_args(argv)

    telemetry = TelemetryLogger()
    _materialize_env_secret("GOOGLE_CREDENTIALS_JSON", args.credentials)
    _materialize_env_secret("GOOGLE_TOKEN_JSON", args.token)

    client = GoogleCalendarClient(credentials_path=args.credentials, token_path=args.token)
    try:
        if not client.authenticate(interactive=False):
            msg = (
                f"Google Calendar token missing or invalid at {args.token}. "
                "Run 'python3 scripts/connect_google.py' to authorize."
            )
            telemetry.error("rollover_auth_failed", {"token_path": str(args.token)})
            print(msg, file=sys.stderr)
            return 1
    except Exception as exc:
        telemetry.error("rollover_auth_exception", {"error": str(exc)})
        print(f"Authentication error: {exc}", file=sys.stderr)
        return 1

    engine = DailyRolloverEngine(
        backend=client,
        calendar_id=args.calendar_id,
        timezone_name=args.timezone,
        min_lookback_date=args.min_lookback,
        telemetry=telemetry,
    )

    report = engine.run(today=args.date, dry_run=args.dry_run)
    print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))

    if report.errors:
        telemetry.error("rollover_partial_errors", {"error_count": len(report.errors)})
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
