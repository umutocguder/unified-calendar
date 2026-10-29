<!-- Created by 11Hopem -->
# Unified Calendar & Google API Sync Hub (`unified-calendar`)

<div align="center">
  <img src="assets/images/logo.svg" alt="unified-calendar Logo" width="120" />
  <p><strong>Master Calendar Hub with Direct Google API, Apple iCloud, and City Tech Events Integration</strong></p>
  <p>
    <a href="https://github.com/umutocguder/unified-calendar"><img src="https://img.shields.io/badge/GitHub-Private%20Repo-blue" alt="GitHub Repo" /></a>
    <img src="https://img.shields.io/badge/Google%20API-v3%20Ready-4285F4" alt="Google Calendar API" />
    <img src="https://img.shields.io/badge/Tests-8%20Passed%20(100%25)-brightgreen" alt="Tests" />
    <img src="https://img.shields.io/badge/Architecture-Modular-purple" alt="Architecture" />
    <a href="https://11hopem.com"><img src="https://img.shields.io/badge/Created%20by-11Hopem-blueviolet" alt="11Hopem" /></a>
  </p>
</div>

---

## 1. Overview & Vision
`unified-calendar` is an intelligent calendar consolidation and synchronization platform. Instead of checking Google Calendar, Apple Calendar, Outlook, and local event listings separately, this project connects them into a unified scheduling engine:

- **Direct Google Calendar API (v3) Integration:** Authenticates via official Google OAuth2 to read, list, and stream Google Calendar events directly into your workspace.
- **Multi-Provider Aggregation:** Reads Apple Calendar (iCloud/iCal), Microsoft Outlook (Exchange ICS), and public tech talks/city event calendars.
- **Smart Deduplication:** Eliminates recurring or cross-calendar duplicate entries using date-time and title normalization.
- **Conflict & Overlap Detection:** Analyzes overlaps across personal, work, and social events with minute-level precision.
- **Smart Categorization & AI Insights:** Tags events into `work`, `tech_talks`, `fitness_sports`, `finance_bills`, and `city_events`, identifying free focus slots for deep work.
- **Universal Master Export:** Generates clean `unified_master.ics` and `unified_master.json` feeds suitable for subscription on iPhone, Mac Calendar, or web apps.

---

## 2. Project Registry
- **Repository Path:** `/Users/umut/mycodespaces/unified-calendar`
- **GitHub Remote:** `https://github.com/umutocguder/unified-calendar` (Private)
- **Google API Version:** Google Calendar API v3 (`google-api-python-client`)
- **Maintainer:** [11Hopem](https://11hopem.com) `<umutocgdr@gmail.com>`

---

## 3. Architecture & Directory Tree
```
unified-calendar/
├── .github/workflows/
│   └── ci-cd.yml                   # Automated test & lint CI pipeline
├── assets/images/
│   └── logo.svg                    # Dedicated branding vector logo
├── config/
│   └── calendars.example.json      # Configuration template for external calendar feeds
├── data/                           # Exported ICS, JSON feeds, and OAuth tokens (git ignored)
├── scripts/
│   ├── connect_google.py           # Interactive Google Calendar API OAuth authenticator
│   └── sync_calendars.py           # Unified calendar aggregation runner
├── src/
│   ├── __init__.py                 # Package marker
│   ├── calendar_aggregator.py      # Core RFC 5545 ICS parser & CalendarEvent model
│   ├── google_calendar_client.py   # Direct Google Calendar API v3 client
│   ├── deduplicator.py             # Event deduplication engine
│   ├── conflict_detector.py        # Schedule conflict analyzer
│   ├── event_categorizer.py        # Event categorizer & AI tagger
│   └── exporter.py                 # Master ICS and JSON exporter
├── tests/
│   ├── __init__.py                 # Test package marker
│   ├── test_calendar_engine.py     # Aggregator, deduplication & conflict tests
│   └── test_google_calendar.py     # Google API client tests
├── package.json                    # Project metadata & npm script runners
├── AGENTS.md                       # Project engineering standards
├── CLAUDE.md                       # Claude Code instructions link
├── WORKLOG.md                      # AI handoff changelog
└── README.md                       # Comprehensive guide
```

---

## 4. Connecting Google Calendar API

### Step 1: Obtain Google OAuth Credentials
1. Open the [Google Cloud Console](https://console.cloud.google.com).
2. Create or select a project (e.g., `hopem-software-cloud` or your developer project).
3. Enable the **Google Calendar API**.
4. Navigate to **APIs & Services > Credentials** and create an **OAuth 2.0 Client ID** (Application type: *Desktop App*).
5. Download the JSON and save it as:
   ```bash
   config/credentials.json
   ```

### Step 2: Authenticate
Run the authentication script:
```bash
python3 scripts/connect_google.py
```
A browser window will open asking for permission. Once granted, tokens are safely cached in `data/token.json` (protected and git-ignored).

---

## 5. Verification & Testing
Run all automated tests across the calendar engine and Google API client:
```bash
python3 -m unittest discover -s tests
```
Output:
```text
Ran 8 tests in 0.002s
OK
```

---

## 6. Attribution & Legal
Created by **[11Hopem](https://11hopem.com)**.  
Copyright (c) 2026 11Hopem. All rights reserved.  
Licensed under the 11Hopem Proprietary License.
