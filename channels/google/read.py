"""Bounded, read-only Gmail metadata and Calendar event access."""

from __future__ import annotations

from datetime import datetime, timedelta
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from channels.google.oauth import GoogleOAuth, GoogleOAuthError

GMAIL_MESSAGES_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
CALENDAR_EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
GOOGLE_READ_TIMEOUT_S = 8.0
MAX_RESULTS = 5
MAX_QUERY_LENGTH = 512
MAX_API_RESPONSE_BYTES = 256 * 1024
MAX_CALENDAR_RANGE = timedelta(days=31)
MESSAGE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,512}$")
CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


class GoogleReadError(ValueError):
    """A bounded Google read operation failed safely."""


def _clean_text(value: Any, maximum: int) -> str:
    if not isinstance(value, str):
        return ""
    return CONTROL_RE.sub(" ", value).strip()[:maximum]


def _parse_rfc3339(value: Any, field: str) -> tuple[str, datetime]:
    if not isinstance(value, str) or not value or len(value) > 40:
        raise GoogleReadError(f"{field} must be an RFC 3339 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise GoogleReadError(f"{field} must be an RFC 3339 timestamp") from exc
    if parsed.tzinfo is None:
        raise GoogleReadError(f"{field} must include a timezone")
    return value, parsed


class GoogleReadClient:
    """Call only fixed Google GET endpoints and return bounded metadata."""

    def __init__(self, timeout_s: float = GOOGLE_READ_TIMEOUT_S) -> None:
        if not 1 <= timeout_s <= 15:
            raise ValueError("Google read timeout must be between 1 and 15 seconds")
        self._timeout_s = timeout_s

    def search_gmail(self, access_token: str, query: Any, limit: Any = MAX_RESULTS) -> dict[str, Any]:
        if not isinstance(query, str) or not query.strip() or len(query) > MAX_QUERY_LENGTH:
            raise GoogleReadError(f"Gmail query must be 1 to {MAX_QUERY_LENGTH} characters")
        if CONTROL_RE.search(query):
            raise GoogleReadError("Gmail query must not contain control characters")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_RESULTS:
            raise GoogleReadError(f"Gmail result limit must be from 1 to {MAX_RESULTS}")

        listing = self._get_json(
            GMAIL_MESSAGES_URL,
            access_token,
            {
                "q": query.strip(),
                "maxResults": limit,
                "fields": "messages(id,threadId),nextPageToken",
            },
        )
        messages = listing.get("messages", [])
        if not isinstance(messages, list) or len(messages) > limit:
            raise GoogleReadError("Gmail returned an invalid message list")

        results: list[dict[str, str]] = []
        for item in messages:
            if not isinstance(item, dict):
                raise GoogleReadError("Gmail returned an invalid message reference")
            message_id = item.get("id")
            thread_id = item.get("threadId", "")
            if not isinstance(message_id, str) or not MESSAGE_ID_RE.fullmatch(message_id):
                raise GoogleReadError("Gmail returned an invalid message ID")
            if not isinstance(thread_id, str) or not MESSAGE_ID_RE.fullmatch(thread_id):
                raise GoogleReadError("Gmail returned an invalid thread ID")
            details = self._get_json(
                f"{GMAIL_MESSAGES_URL}/{urllib.parse.quote(message_id, safe='')}",
                access_token,
                {
                    "format": "metadata",
                    "metadataHeaders": ["From", "Subject", "Date"],
                    "fields": "id,threadId,snippet,payload(headers(name,value))",
                },
            )
            if details.get("id") != message_id or details.get("threadId") != thread_id:
                raise GoogleReadError("Gmail returned a mismatched message")
            header_values: dict[str, str] = {}
            payload = details.get("payload", {})
            headers = payload.get("headers", []) if isinstance(payload, dict) else None
            if not isinstance(headers, list) or len(headers) > 32:
                raise GoogleReadError("Gmail returned invalid message metadata")
            for header in headers:
                if isinstance(header, dict) and isinstance(header.get("name"), str):
                    name = header["name"].lower()
                    if name in {"from", "subject", "date"} and name not in header_values:
                        header_values[name] = _clean_text(header.get("value"), 256)
            results.append({
                "from": header_values.get("from", ""),
                "subject": header_values.get("subject", ""),
                "date": header_values.get("date", ""),
                "snippet": _clean_text(details.get("snippet"), 500),
            })
        return {"messages": results, "more_results_available": bool(listing.get("nextPageToken"))}

    def list_calendar_events(
        self,
        access_token: str,
        time_min: Any,
        time_max: Any,
        limit: Any = MAX_RESULTS,
    ) -> dict[str, Any]:
        minimum, parsed_min = _parse_rfc3339(time_min, "time_min")
        maximum, parsed_max = _parse_rfc3339(time_max, "time_max")
        if parsed_min >= parsed_max or parsed_max - parsed_min > MAX_CALENDAR_RANGE:
            raise GoogleReadError("Calendar range must be positive and no longer than 31 days")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_RESULTS:
            raise GoogleReadError(f"Calendar result limit must be from 1 to {MAX_RESULTS}")

        response = self._get_json(
            CALENDAR_EVENTS_URL,
            access_token,
            {
                "timeMin": minimum,
                "timeMax": maximum,
                "singleEvents": "true",
                "orderBy": "startTime",
                "maxResults": limit,
                "fields": "items(id,summary,start,end,location),nextPageToken",
            },
        )
        events = response.get("items", [])
        if not isinstance(events, list) or len(events) > limit:
            raise GoogleReadError("Calendar returned an invalid event list")
        results: list[dict[str, str]] = []
        for event in events:
            if not isinstance(event, dict) or not isinstance(event.get("id"), str):
                raise GoogleReadError("Calendar returned an invalid event")
            start = event.get("start", {})
            end = event.get("end", {})
            if not isinstance(start, dict) or not isinstance(end, dict):
                raise GoogleReadError("Calendar returned invalid event times")
            results.append({
                "summary": _clean_text(event.get("summary"), 256),
                "start": _clean_text(start.get("dateTime") or start.get("date"), 64),
                "end": _clean_text(end.get("dateTime") or end.get("date"), 64),
                "location": _clean_text(event.get("location"), 256),
            })
        return {"events": results, "more_results_available": bool(response.get("nextPageToken"))}

    def _get_json(self, endpoint: str, access_token: str, params: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(access_token, str) or not access_token:
            raise GoogleReadError("Google access token is unavailable")
        query = urllib.parse.urlencode(params, doseq=True)
        request = urllib.request.Request(
            f"{endpoint}?{query}",
            headers={"Authorization": f"Bearer {access_token}", "Accept": "application/json"},
            method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout_s) as response:
                raw = response.read(MAX_API_RESPONSE_BYTES + 1)
                if len(raw) > MAX_API_RESPONSE_BYTES:
                    raise GoogleReadError("Google response exceeded the size limit")
                payload = json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise GoogleReadError(f"Google read request failed (HTTP {exc.code})") from exc
        except GoogleReadError:
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise GoogleReadError("Google read service is unavailable") from exc
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise GoogleReadError("Google returned invalid read data") from exc
        if not isinstance(payload, dict):
            raise GoogleReadError("Google returned invalid read data")
        return payload


class GoogleReadService:
    def __init__(self, oauth: GoogleOAuth, client: GoogleReadClient | None = None) -> None:
        self._oauth = oauth
        self._client = client or GoogleReadClient()

    def search_gmail(self, query: Any, limit: Any = MAX_RESULTS) -> dict[str, Any]:
        return self._client.search_gmail(self._oauth.access_token(), query, limit)

    def list_calendar_events(self, time_min: Any, time_max: Any, limit: Any = MAX_RESULTS) -> dict[str, Any]:
        return self._client.list_calendar_events(self._oauth.access_token(), time_min, time_max, limit)

    def status(self) -> dict[str, Any]:
        return self._oauth.status()
