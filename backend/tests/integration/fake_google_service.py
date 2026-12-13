"""
A fake of the Google Calendar API v3 for the local compose stack, so the calendar integration tests run without
Google.

Standard library only: it runs in a plain python image (docker-compose.yml, service `fake-google`). The API calls it
because local compose sets GOOGLE_CALENDAR_API_URL to it, which the API refuses unless APP_ENV=local.

Tokens come from the fake Clerk (fake_clerk_service.py): `gtoken:<user id>`. A token for a user whose id contains
`revoked` gets 401, as Google answers a revoked token. Any other `Authorization` is 401 too.

Calendars, the same for every user:
- `<user id>@example.com`: the user's own primary calendar (owner). Only that user may write to it.
- `familjen@group.calendar.google.com` ("Familjen", writer) and `helgdagar@group.calendar.google.com` ("Helgdagar",
  reader, so never listed for picking and every write is 403).
- Ids starting with `it-`, which tests make up so their entries never mix: writer for everyone, named after the id,
  but not listed. Prefixes change that: `it-readonly-` is reader (writes 403), `it-gone-` doesn't exist (404), and
  `it-locked-` reads fine but refuses every write with 403 forbidden, as when the writer lost access.

Events are kept in memory per calendar, like Google: deleting one marks it cancelled, PUT on a cancelled event
restores it, POST of an existing id is 409. Bodies are checked for the fields the API must send.

Only for tests, with no token: GET /test/calendars/{calendar id}/events → every event in it, cancelled ones included,
each with `writtenBy` (the user whose token wrote it last).
"""

from __future__ import annotations

import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

PORT = int(os.environ.get("FAKE_GOOGLE_PORT", "8080"))
PREFIX = "/calendar/v3"

_events: dict[str, dict[str, dict]] = {}  # calendar id → event id → event
_lock = threading.Lock()

_CALENDAR_LIST = re.compile(rf"^{PREFIX}/users/me/calendarList$")
_CALENDAR_LIST_ENTRY = re.compile(rf"^{PREFIX}/users/me/calendarList/([^/]+)$")
_EVENTS = re.compile(rf"^{PREFIX}/calendars/([^/]+)/events$")
_EVENT = re.compile(rf"^{PREFIX}/calendars/([^/]+)/events/([^/]+)$")
_TEST_EVENTS = re.compile(r"^/test/calendars/([^/]+)/events$")
_EVENT_ID = re.compile(r"^[a-v0-9]{5,1024}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ROLES = ["freeBusyReader", "reader", "writer", "owner"]


def _calendar(user_id: str, calendar_id: str) -> dict | None:
    """The user's calendar list entry for the calendar, or None if it doesn't exist for them."""
    if calendar_id == f"{user_id}@example.com":
        return {
            "id": calendar_id,
            "summary": user_id,
            "primary": True,
            "accessRole": "owner",
            "backgroundColor": "#9FE1E7",
        }
    if calendar_id == "familjen@group.calendar.google.com":
        return {
            "id": calendar_id,
            "summary": "Familjen",
            "summaryOverride": "Familjen",
            "accessRole": "writer",
            "backgroundColor": "#F83A22",
        }
    if calendar_id == "helgdagar@group.calendar.google.com":
        return {"id": calendar_id, "summary": "Helgdagar", "accessRole": "reader", "backgroundColor": "#16A765"}
    if calendar_id.startswith("it-gone-") or not calendar_id.startswith("it-"):
        return None
    role = "reader" if calendar_id.startswith("it-readonly-") else "writer"
    return {"id": calendar_id, "summary": calendar_id.split("@")[0], "accessRole": role, "backgroundColor": "#7BD148"}


def _listed(user_id: str) -> list[dict]:
    ids = [f"{user_id}@example.com", "familjen@group.calendar.google.com", "helgdagar@group.calendar.google.com"]
    return [entry for entry in (_calendar(user_id, i) for i in ids) if entry is not None]


def _check_event(body: dict, event_id: str) -> str | None:
    """What's wrong with an event body the API sent, or None."""
    if not _EVENT_ID.match(event_id) or body.get("id", event_id) != event_id:
        return "invalid event id"
    for key in ("start", "end"):
        if not isinstance(body.get(key), dict) or not _DATE.match(str(body[key].get("date", ""))):
            return f"{key}.date missing"
    if not isinstance(body.get("summary"), str) or not body["summary"]:
        return "summary missing"
    if body.get("colorId") not in [str(n) for n in range(1, 12)]:
        return "invalid colorId"
    return None


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        url = urlsplit(self.path)
        if url.path == "/health":
            return self._json(200, {"status": "ok"})
        if match := _TEST_EVENTS.match(url.path):
            with _lock:
                events = list(_events.get(unquote(match.group(1)), {}).values())
            return self._json(200, {"items": events})
        user_id = self._user()
        if user_id is None:
            return
        if _CALENDAR_LIST.match(url.path):
            minimum = parse_qs(url.query).get("minAccessRole", ["freeBusyReader"])[0]
            items = [e for e in _listed(user_id) if _ROLES.index(e["accessRole"]) >= _ROLES.index(minimum)]
            return self._json(200, {"kind": "calendar#calendarList", "items": items})
        if match := _CALENDAR_LIST_ENTRY.match(url.path):
            entry = _calendar(user_id, unquote(match.group(1)))
            if entry is None:
                return self._error(404, "notFound")
            return self._json(200, entry)
        self._error(404, "notFound")

    def do_POST(self) -> None:  # noqa: N802
        body = self._body()
        user_id = self._user()
        if user_id is None:
            return
        match = _EVENTS.match(urlsplit(self.path).path)
        if not match:
            return self._error(404, "notFound")
        calendar_id = unquote(match.group(1))
        if not self._writable(user_id, calendar_id):
            return
        event_id = str(body.get("id", ""))
        if problem := _check_event(body, event_id):
            return self._error(400, "invalid", problem)
        with _lock:
            calendar = _events.setdefault(calendar_id, {})
            if event_id in calendar:
                return self._error(409, "duplicate")
            calendar[event_id] = {**body, "status": "confirmed", "writtenBy": user_id}
        self._json(200, calendar[event_id])

    def do_PUT(self) -> None:  # noqa: N802
        body = self._body()
        user_id = self._user()
        if user_id is None:
            return
        match = _EVENT.match(urlsplit(self.path).path)
        if not match:
            return self._error(404, "notFound")
        calendar_id, event_id = unquote(match.group(1)), unquote(match.group(2))
        if not self._writable(user_id, calendar_id):
            return
        if problem := _check_event(body, event_id):
            return self._error(400, "invalid", problem)
        with _lock:
            calendar = _events.setdefault(calendar_id, {})
            if event_id not in calendar:
                return self._error(404, "notFound")
            calendar[event_id] = {**body, "status": body.get("status", "confirmed"), "writtenBy": user_id}
        self._json(200, calendar[event_id])

    def do_DELETE(self) -> None:  # noqa: N802
        user_id = self._user()
        if user_id is None:
            return
        match = _EVENT.match(urlsplit(self.path).path)
        if not match:
            return self._error(404, "notFound")
        calendar_id, event_id = unquote(match.group(1)), unquote(match.group(2))
        if not self._writable(user_id, calendar_id):
            return
        with _lock:
            event = _events.get(calendar_id, {}).get(event_id)
            if event is None:
                return self._error(404, "notFound")
            if event["status"] == "cancelled":
                return self._error(410, "deleted")
            event["status"] = "cancelled"
            event["writtenBy"] = user_id
        self.send_response(204)
        self.end_headers()

    def _user(self) -> str | None:
        auth = self.headers.get("Authorization", "")
        if not auth.startswith("Bearer gtoken:") or "revoked" in auth:
            self._error(401, "authError")
            return None
        return auth.removeprefix("Bearer gtoken:")

    def _writable(self, user_id: str, calendar_id: str) -> bool:
        entry = _calendar(user_id, calendar_id)
        if entry is None and calendar_id.endswith("@example.com"):
            entry = {"accessRole": "reader"}  # someone else's primary calendar
        if entry is None:
            self._error(404, "notFound")
            return False
        if entry["accessRole"] not in ("writer", "owner") or calendar_id.startswith("it-locked-"):
            self._error(403, "forbidden")
            return False
        return True

    def _body(self) -> dict:
        data = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        try:
            body = json.loads(data or b"{}")
        except ValueError:
            return {}
        return body if isinstance(body, dict) else {}

    def _error(self, status: int, reason: str, message: str | None = None) -> None:
        self._json(
            status,
            {
                "error": {
                    "code": status,
                    "message": message or reason,
                    "errors": [{"reason": reason, "message": message or reason}],
                }
            },
        )

    def _json(self, status: int, payload: dict) -> None:
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        pass


if __name__ == "__main__":
    print(f"Fake Google Calendar on :{PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
