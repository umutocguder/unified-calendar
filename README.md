<!-- Created by 11Hopem -->
# unified-calendar

Merges Google, Apple and Outlook calendars into one feed, removes duplicates, shows conflicts, and tidies the main Google calendar (`All`) every morning.

## Setup

1. In Google Cloud Console enable the Google Calendar API and create an OAuth client of type *Desktop App*.
2. Save the JSON as `config/credentials.json`.
3. Run `python3 scripts/connect_google.py` and approve in the browser. The token goes to `data/token.json` (git-ignored).

## Use

```bash
python3 scripts/sync_calendars.py               # writes unified_master.ics and .json
python3 scripts/rollover_calendar.py --dry-run  # always preview first
python3 scripts/rollover_calendar.py            # changes the real calendar
python3 -m unittest discover -s tests
```

## What the morning run changes

1. Deletes past, unfinished single days of daily events. The series itself stays.
2. Deletes past sport events.
3. Deletes past copies of routines that already repeat today or tomorrow.
4. Moves all other past events to today.
5. Moves one-off events between 00:00 and 09:00 today forward by 6 days.

It runs twice on purpose: GitHub Actions at 09:00 Istanbul time (`daily-rollover.yml`, needs the secrets `GOOGLE_CREDENTIALS_JSON` and `GOOGLE_TOKEN_JSON`) and a LaunchAgent at login and 09:05 (`scripts/install_launchd.sh`).

---
Created by [11Hopem](https://11hopem.com) · Copyright (c) 2026 11Hopem. All rights reserved.
