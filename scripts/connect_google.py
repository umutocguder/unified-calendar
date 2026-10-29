# Created by 11Hopem
# Copyright (c) 2026 11Hopem. All rights reserved.
# Licensed under 11Hopem Proprietary License.

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.google_calendar_client import GoogleCalendarClient


def main():
    parser = argparse.ArgumentParser(description="Authenticate and test Google Calendar API connection.")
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
        help="Path to save token.json",
    )
    args = parser.parse_args()

    print("==================================================")
    print("   11Hopem — Google Calendar API Connector       ")
    print("==================================================")

    client = GoogleCalendarClient(credentials_path=args.credentials, token_path=args.token)

    if not args.credentials.exists() and not client.is_authenticated():
        print(f"\n[!] Credentials file not found at: {args.credentials}")
        print("\nHow to get your credentials.json:")
        print("1. Go to Google Cloud Console: https://console.cloud.google.com")
        print("2. Enable Google Calendar API.")
        print("3. Create Credentials -> OAuth 2.0 Client ID (Desktop App).")
        print("4. Download JSON and save as: config/credentials.json\n")
        print("Alternatively, if you use the Antigravity 'gcalendar' plugin, sign in from Plugins Manager.")
        sys.exit(1)

    print("\nAuthenticating with Google Calendar API...")
    success = client.authenticate(interactive=True)
    if success:
        print("[✓] Successfully authenticated with Google Calendar API!")
        calendars = client.list_calendars()
        print(f"[✓] Found {len(calendars)} calendar(s):")
        for cal in calendars:
            print(f"  - {cal.get('summary')} (ID: {cal.get('id')})")
    else:
        print("[X] Failed to authenticate.")


if __name__ == "__main__":
    main()
