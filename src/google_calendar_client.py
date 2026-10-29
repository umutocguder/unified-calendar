# Created by 11Hopem
# Copyright (c) 2026 11Hopem. All rights reserved.
# Licensed under 11Hopem Proprietary License.

import datetime
from pathlib import Path
from typing import List, Optional, Dict, Any

try:
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    GOOGLE_API_AVAILABLE = True
except ImportError:
    GOOGLE_API_AVAILABLE = False

from src.calendar_aggregator import CalendarEvent

# Calendar Read/Write Scopes
SCOPES = [
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/calendar.events",
]


class GoogleCalendarClient:
    """Official Google Calendar API v3 integration client."""

    def __init__(self, credentials_path: Path, token_path: Path):
        self.credentials_path = credentials_path
        self.token_path = token_path
        self.creds: Optional[Any] = None
        self.service: Optional[Any] = None

    def is_authenticated(self) -> bool:
        """Checks if a valid, active token exists."""
        if not GOOGLE_API_AVAILABLE:
            return False
        if not self.token_path.exists():
            return False
        try:
            creds = Credentials.from_authorized_user_file(str(self.token_path), SCOPES)
            return creds and creds.valid
        except Exception:
            return False

    def authenticate(self, interactive: bool = True) -> bool:
        """Authenticates user via OAuth2 flow."""
        if not GOOGLE_API_AVAILABLE:
            raise RuntimeError("Google API packages are not installed. Run: pip install google-api-python-client google-auth-oauthlib")

        creds = None
        if self.token_path.exists():
            try:
                creds = Credentials.from_authorized_user_file(str(self.token_path), SCOPES)
            except Exception:
                creds = None

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            elif interactive:
                if not self.credentials_path.exists():
                    raise FileNotFoundError(
                        f"Google OAuth credentials file not found at: {self.credentials_path}.\n"
                        f"Please place your OAuth client ID file (credentials.json) in config/ or root."
                    )
                flow = InstalledAppFlow.from_client_secrets_file(str(self.credentials_path), SCOPES)
                creds = flow.run_local_server(port=0)

            if creds:
                self.token_path.parent.mkdir(parents=True, exist_ok=True)
                self.token_path.write_text(creds.to_json(), encoding="utf-8")

        self.creds = creds
        if self.creds:
            self.service = build("calendar", "v3", credentials=self.creds)
            return True
        return False

    def list_calendars(self) -> List[Dict[str, Any]]:
        """Retrieves list of all calendars accessible by the user."""
        if not self.service:
            if not self.authenticate(interactive=False):
                return []

        result = self.service.calendarList().list().execute()
        return result.get("items", [])

    def fetch_events(
        self,
        calendar_id: str = "primary",
        time_min: Optional[datetime.datetime] = None,
        max_results: int = 100,
    ) -> List[CalendarEvent]:
        """Fetches events from a specific Google Calendar and converts to CalendarEvent objects."""
        if not self.service:
            if not self.authenticate(interactive=False):
                return []

        if not time_min:
            time_min = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=30)

        events_result = (
            self.service.events()
            .list(
                calendarId=calendar_id,
                timeMin=time_min.isoformat(),
                maxResults=max_results,
                singleEvents=True,
                orderBy="startTime",
            )
            .execute()
        )

        items = events_result.get("items", [])
        standardized_events: List[CalendarEvent] = []

        for item in items:
            start_info = item.get("start", {})
            end_info = item.get("end", {})

            # Check all day vs timed
            if "dateTime" in start_info:
                start_dt = datetime.datetime.fromisoformat(start_info["dateTime"].replace("Z", "+00:00"))
                end_dt = datetime.datetime.fromisoformat(end_info["dateTime"].replace("Z", "+00:00"))
                is_all_day = False
            elif "date" in start_info:
                start_dt = datetime.datetime.fromisoformat(start_info["date"])
                end_dt = datetime.datetime.fromisoformat(end_info["date"])
                is_all_day = True
            else:
                continue

            event = CalendarEvent(
                uid=item.get("id", f"gcal-{hash(item.get('summary', ''))}"),
                summary=item.get("summary", "Untitled Event"),
                start_time=start_dt,
                end_time=end_dt,
                source_calendar=f"Google ({calendar_id})",
                location=item.get("location"),
                description=item.get("description"),
                is_all_day=is_all_day,
            )
            standardized_events.append(event)

        return standardized_events
