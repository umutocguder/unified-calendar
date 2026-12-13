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
    from googleapiclient.errors import HttpError
    GOOGLE_API_AVAILABLE = True
except ImportError:
    HttpError = Exception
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
        if self.creds and self.creds.valid:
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

    def _ensure_service(self) -> Any:
        """Ensure an authenticated Google Calendar API service handle is ready."""
        if not self.service:
            if not self.authenticate(interactive=False):
                raise RuntimeError("Google Calendar client is not authenticated.")
        return self.service

    def list_raw_events(
        self,
        calendar_id: str,
        time_min: datetime.datetime,
        time_max: datetime.datetime,
        single_events: bool = True,
        page_size: int = 250,
    ) -> List[Dict[str, Any]]:
        """List all raw Google Calendar API event objects across pages."""
        service = self._ensure_service()
        items: List[Dict[str, Any]] = []
        page_token: Optional[str] = None

        while True:
            kwargs: Dict[str, Any] = {
                "calendarId": calendar_id,
                "timeMin": time_min.isoformat(),
                "timeMax": time_max.isoformat(),
                "singleEvents": single_events,
                "maxResults": page_size,
            }
            if single_events:
                kwargs["orderBy"] = "startTime"
            if page_token:
                kwargs["pageToken"] = page_token

            response = service.events().list(**kwargs).execute()
            items.extend(response.get("items", []))
            page_token = response.get("nextPageToken")
            if not page_token:
                break

        return items

    def get_event(self, calendar_id: str, event_id: str) -> Dict[str, Any]:
        """Fetch a single Google Calendar event (or recurring master) by ID."""
        service = self._ensure_service()
        return service.events().get(calendarId=calendar_id, eventId=event_id).execute()

    def patch_event_times(
        self,
        calendar_id: str,
        event_id: str,
        start_payload: Dict[str, Any],
        end_payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Update start and end timestamps of a single event without notifying attendees."""
        service = self._ensure_service()
        return (
            service.events()
            .patch(
                calendarId=calendar_id,
                eventId=event_id,
                body={"start": start_payload, "end": end_payload},
                sendUpdates="none",
            )
            .execute()
        )

    def delete_single_recurring_instance(
        self,
        calendar_id: str,
        instance_event: Dict[str, Any],
    ) -> bool:
        """
        Safely cancel ONLY one occurrence of a recurring series.

        Refuses to proceed if the payload looks like a recurring master or non-recurring event.
        Returns True if deleted, False if already absent (404/410).
        """
        event_id = instance_event.get("id")
        recurring_id = instance_event.get("recurringEventId")

        if not recurring_id:
            raise ValueError(f"Refusing to delete event {event_id!r}: missing recurringEventId.")
        if not event_id or event_id == recurring_id:
            raise ValueError(f"Refusing to delete master recurring event {event_id!r}.")
        if "recurrence" in instance_event:
            raise ValueError(f"Refusing to delete event {event_id!r}: contains recurrence rules (master event).")

        service = self._ensure_service()
        try:
            service.events().delete(
                calendarId=calendar_id,
                eventId=event_id,
                sendUpdates="none",
            ).execute()
            return True
        except HttpError as exc:
            status = getattr(getattr(exc, "resp", None), "status", None)
            if status in (404, 410):
                return False
            raise

    def delete_single_non_recurring_event(
        self,
        calendar_id: str,
        single_event: Dict[str, Any],
    ) -> bool:
        """
        Safely delete ONLY a single non-recurring event (never a recurring master or instance).

        Returns True if deleted, False if already absent (404/410).
        """
        event_id = single_event.get("id")
        if not event_id:
            raise ValueError("Refusing to delete event without an id.")
        if single_event.get("recurringEventId"):
            raise ValueError(
                f"Refusing to delete recurring instance {event_id!r} via non-recurring delete."
            )
        if "recurrence" in single_event:
            raise ValueError(
                f"Refusing to delete master recurring event {event_id!r}."
            )

        service = self._ensure_service()
        try:
            service.events().delete(
                calendarId=calendar_id,
                eventId=event_id,
                sendUpdates="none",
            ).execute()
            return True
        except HttpError as exc:
            status = getattr(getattr(exc, "resp", None), "status", None)
            if status in (404, 410):
                return False
            raise
