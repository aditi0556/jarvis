"""Google Calendar (primary calendar) through the Calendar REST API.

One-time setup: put Google's OAuth client file at ./credentials.json, then run
`./jarvis --connect-calendar` and approve in the browser. The sign-in token is
saved to data/google_token.json (private: it grants calendar access).

Reading and adding events happens directly when asked. Changing or deleting
an existing event needs the user's approval.
"""
import datetime as dt
import os

from google.auth.transport.requests import AuthorizedSession, Request
from google.oauth2.credentials import Credentials

import config
from .registry import tool

SCOPES = ["https://www.googleapis.com/auth/calendar.events"]
CLIENT_FILE = config.ROOT / "credentials.json"
TOKEN_FILE = config.DATA_DIR / "google_token.json"
API = "https://www.googleapis.com/calendar/v3/calendars/primary/events"


def is_connected():
    return TOKEN_FILE.exists()


def _save(creds):
    TOKEN_FILE.write_text(creds.to_json())
    os.chmod(TOKEN_FILE, 0o600)


def connect():
    """Interactive sign-in in the browser (run once)."""
    from google_auth_oauthlib.flow import InstalledAppFlow
    if not CLIENT_FILE.exists():
        raise SystemExit(f"Missing {CLIENT_FILE}. Follow the Calendar steps in README.md first.")
    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_FILE), SCOPES)
    creds = flow.run_local_server(port=0, open_browser=True,
                                  success_message="Jarvis is connected to your calendar. You can close this tab.")
    _save(creds)


def _session():
    if not TOKEN_FILE.exists():
        raise RuntimeError("Google Calendar isn't connected. The user must run: ./jarvis --connect-calendar")
    creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if not creds.valid:
        if creds.refresh_token:
            creds.refresh(Request())
            _save(creds)
        else:
            raise RuntimeError("Calendar sign-in expired. The user must run: ./jarvis --connect-calendar")
    return AuthorizedSession(creds)


def _call(method, url, **kw):
    r = _session().request(method, url, timeout=20, **kw)
    if r.status_code >= 400:
        try:
            msg = r.json()["error"]["message"]
        except Exception:
            msg = r.text[:200]
        raise RuntimeError(f"Google Calendar error {r.status_code}: {msg}")
    return r.json() if r.content else {}


def _local_tz():
    return dt.datetime.now().astimezone().tzinfo


def _parse_when(text):
    """'2026-12-12 15:30' -> aware datetime;  '2026-12-12' -> date (all-day)."""
    text = text.strip().replace("T", " ")
    try:
        if len(text) <= 10:
            return dt.date.fromisoformat(text)
        return dt.datetime.fromisoformat(text).replace(tzinfo=None).replace(tzinfo=_local_tz())
    except ValueError:
        raise ValueError(f"Couldn't read the time '{text}'. Use YYYY-MM-DD HH:MM or YYYY-MM-DD.")


def _when_json(value):
    if isinstance(value, dt.datetime):
        return {"dateTime": value.isoformat()}
    return {"date": value.isoformat()}


def _simplify(e):
    start, end = e.get("start", {}), e.get("end", {})
    return {
        "id": e.get("id"),
        "title": e.get("summary", "(no title)"),
        "start": start.get("dateTime") or start.get("date"),
        "end": end.get("dateTime") or end.get("date"),
        "all_day": "date" in start,
        "location": e.get("location"),
        "meet_link": e.get("hangoutLink"),
    }


def upcoming(days=7, query=None, start_date=None, limit=50):
    tz = _local_tz()
    if start_date:
        begin = dt.datetime.combine(dt.date.fromisoformat(start_date), dt.time(), tz)
    else:
        begin = dt.datetime.now(tz)
    params = {"timeMin": begin.isoformat(), "timeMax": (begin + dt.timedelta(days=days)).isoformat(),
              "singleEvents": "true", "orderBy": "startTime", "maxResults": limit}
    if query:
        params["q"] = query
    return [_simplify(e) for e in _call("GET", API, params=params).get("items", [])]


@tool("list_events", "List calendar events. Defaults to the next 7 days from now. Use start_date to look "
      "at a specific day (with days=1), and query to search by text.",
      {"days": {"type": "integer", "description": "How many days to cover, default 7"},
       "start_date": {"type": "string", "description": "YYYY-MM-DD; default now"},
       "query": {"type": "string", "description": "Optional text to search for"}})
def list_events(days=7, start_date=None, query=None):
    events = upcoming(days=int(days or 7), query=query, start_date=start_date)
    return events or "No events in that period."


@tool("add_event", "Add an event to the user's Google Calendar. Use for meetings, classes, appointments, "
      "'put X in my calendar'. Times are local.",
      {"title": {"type": "string"},
       "start": {"type": "string", "description": "YYYY-MM-DD HH:MM, or YYYY-MM-DD for an all-day event"},
       "end": {"type": "string", "description": "Optional, same format as start"},
       "duration_minutes": {"type": "integer", "description": "Used when end is missing; default 60"},
       "location": {"type": "string"},
       "description": {"type": "string"},
       "popup_reminder_minutes": {"type": "integer", "description": "Optional phone/desktop alert before the event"}},
      ["title", "start"])
def add_event(title, start, end=None, duration_minutes=60, location=None, description=None,
              popup_reminder_minutes=None):
    s = _parse_when(start)
    if end:
        e = _parse_when(end)
    elif isinstance(s, dt.datetime):
        e = s + dt.timedelta(minutes=int(duration_minutes or 60))
    else:
        e = s + dt.timedelta(days=1)  # all-day events end the next day (exclusive)
    body = {"summary": title, "start": _when_json(s), "end": _when_json(e)}
    if location:
        body["location"] = location
    if description:
        body["description"] = description
    if popup_reminder_minutes is not None:
        body["reminders"] = {"useDefault": False,
                             "overrides": [{"method": "popup", "minutes": int(popup_reminder_minutes)}]}
    created = _call("POST", API, json=body)
    return {"created": _simplify(created), "link": created.get("htmlLink")}


def _describe_change(a):
    changes = ", ".join(f"{k} → {v}" for k, v in a.items() if k != "event_id" and v)
    return f"CHANGE calendar event {a.get('event_id')}\n  {changes or '(no changes given)'}"


@tool("update_event", "Change an existing calendar event (title, time, location). Get event_id from "
      "list_events first. The user must approve.",
      {"event_id": {"type": "string"}, "title": {"type": "string"},
       "start": {"type": "string", "description": "YYYY-MM-DD HH:MM"},
       "end": {"type": "string", "description": "YYYY-MM-DD HH:MM"},
       "location": {"type": "string"}},
      ["event_id"], confirm=_describe_change)
def update_event(event_id, title=None, start=None, end=None, location=None):
    body = {}
    if title:
        body["summary"] = title
    if location:
        body["location"] = location
    if start:
        s = _parse_when(start)
        body["start"] = _when_json(s)
        if not end:  # keep the same length
            old = _call("GET", f"{API}/{event_id}")
            if "dateTime" in old.get("start", {}) and isinstance(s, dt.datetime):
                length = (dt.datetime.fromisoformat(old["end"]["dateTime"])
                          - dt.datetime.fromisoformat(old["start"]["dateTime"]))
                body["end"] = _when_json(s + length)
    if end:
        body["end"] = _when_json(_parse_when(end))
    if not body:
        return "Nothing to change."
    return {"updated": _simplify(_call("PATCH", f"{API}/{event_id}", json=body))}


@tool("delete_event", "Delete a calendar event by event_id (from list_events). The user must approve.",
      {"event_id": {"type": "string"}, "title": {"type": "string", "description": "Event title, shown to the user"}},
      ["event_id"],
      confirm=lambda a: f"DELETE calendar event: {a.get('title') or a.get('event_id')}")
def delete_event(event_id, title=None):
    _call("DELETE", f"{API}/{event_id}")
    return "Event deleted."
