"""
A fake of Clerk's Backend API for the local compose stack, so the join link integration tests run without Clerk.

Standard library only: it runs in a plain python image (docker-compose.yml, service `fake-clerk`). The API calls it
because local compose sets CLERK_API_URL to it, which the API refuses unless APP_ENV=local.

Every request must carry `Authorization: Bearer <CLERK_SECRET_KEY>`, or it gets 401. Organizations need no setup:
every id exists, named `Household <id>`, except these kinds, which tests use on purpose:
- `org_gone_…`: 404, as for an organization deleted in Clerk.
- `org_broken_…`: 500 on every call.

Memberships are kept in memory. Users named `user_member_…` are members of every organization, like the member who
made a link. Adding a member:
- needs `role` `org:admin`, otherwise 422, so a 200 from the API's accept proves the role;
- answers 400 with code `already_a_member_in_organization` for a member;
- waits 1.5 seconds first for users named `user_slow_…`, so tests can race a second request against it.

Google tokens for the dinner calendar, for any user, by what the user id contains:
- `nogoogle`: no Google account, so an empty list.
- `noscopes`: a token with only the sign-in scopes, as before the member connected Google Calendar.
- anything else: `gtoken:<user id>` with both calendar scopes. The fake Google (fake_google_service.py) reads the user
  from it, and refuses it with 401 when the id contains `revoked`.

The endpoints, with Clerk's shapes (only the fields the API reads):
GET  /v1/organizations/{id}                          → {"object": "organization", "id", "name"}
GET  /v1/organizations/{id}/memberships?user_id=…     → {"data": [{"public_user_data": {"user_id"}}], "total_count"}
POST /v1/organizations/{id}/memberships  {user_id, role} → the membership
GET  /v1/users/{id}/oauth_access_tokens/oauth_google → [{"object": "oauth_access_token", "token", "scopes", …}]
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

SECRET_KEY = os.environ["CLERK_SECRET_KEY"]
PORT = int(os.environ.get("FAKE_CLERK_PORT", "8080"))

_members: set[tuple[str, str]] = set()
_lock = threading.Lock()

_ORGANIZATION = re.compile(r"^/v1/organizations/([^/]+)$")
_MEMBERSHIPS = re.compile(r"^/v1/organizations/([^/]+)/memberships$")
_GOOGLE_TOKEN = re.compile(r"^/v1/users/([^/]+)/oauth_access_tokens/oauth_google$")
_SIGN_IN_SCOPES = ["openid", "https://www.googleapis.com/auth/userinfo.email"]
_CALENDAR_SCOPES = [
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
]


def _google_tokens(user_id: str) -> list[dict]:
    if "nogoogle" in user_id:
        return []
    scopes = _SIGN_IN_SCOPES + ([] if "noscopes" in user_id else _CALENDAR_SCOPES)
    return [
        {
            "object": "oauth_access_token",
            "external_account_id": f"eac_{user_id}",
            "provider_user_id": f"google-{user_id}",
            "token": f"gtoken:{user_id}",
            "expires_at": None,
            "provider": "oauth_google",
            "public_metadata": {},
            "label": None,
            "scopes": scopes,
        }
    ]


def _is_member(org_id: str, user_id: str) -> bool:
    with _lock:
        return user_id.startswith("user_member_") or (org_id, user_id) in _members


def _membership(org_id: str, user_id: str, role: str = "org:admin") -> dict:
    return {
        "object": "organization_membership",
        "role": role,
        "organization": {"object": "organization", "id": org_id},
        # The first name is the part of the id after the last "_" (user_anna → Anna), so a test picks it by user id.
        "public_user_data": {"user_id": user_id, "first_name": user_id.rsplit("_", 1)[-1].capitalize()},
    }


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        url = urlsplit(self.path)
        if url.path == "/health":
            return self._json(200, {"status": "ok"})
        if not self._authorized():
            return
        if match := _ORGANIZATION.match(url.path):
            org_id = match.group(1)
            if not self._organization_exists(org_id):
                return
            return self._json(200, {"object": "organization", "id": org_id, "name": f"Household {org_id}"})
        if match := _MEMBERSHIPS.match(url.path):
            org_id = match.group(1)
            if not self._organization_exists(org_id):
                return
            user_ids = parse_qs(url.query).get("user_id", [])
            data = [_membership(org_id, u) for u in user_ids if _is_member(org_id, u)]
            return self._json(200, {"data": data, "total_count": len(data)})
        if match := _GOOGLE_TOKEN.match(url.path):
            return self._json(200, _google_tokens(match.group(1)))
        self._error(404, "resource_not_found")

    def do_POST(self) -> None:  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if not self._authorized():
            return
        match = _MEMBERSHIPS.match(urlsplit(self.path).path)
        if not match:
            return self._error(404, "resource_not_found")
        org_id = match.group(1)
        if not self._organization_exists(org_id):
            return
        user_id, role = body.get("user_id"), body.get("role")
        if not isinstance(user_id, str) or role != "org:admin":
            return self._error(422, "form_param_value_invalid")
        if user_id.startswith("user_slow_"):
            time.sleep(1.5)
        with _lock:
            if user_id.startswith("user_member_") or (org_id, user_id) in _members:
                return self._error(400, "already_a_member_in_organization")
            _members.add((org_id, user_id))
        self._json(200, _membership(org_id, user_id, role))

    def _authorized(self) -> bool:
        if self.headers.get("Authorization") == f"Bearer {SECRET_KEY}":
            return True
        self._error(401, "authentication_invalid")
        return False

    def _organization_exists(self, org_id: str) -> bool:
        if org_id.startswith("org_gone_"):
            self._error(404, "resource_not_found")
            return False
        if org_id.startswith("org_broken_"):
            self._error(500, "internal_clerk_error")
            return False
        return True

    def _error(self, status: int, code: str) -> None:
        self._json(status, {"errors": [{"code": code, "message": code, "long_message": code}]})

    def _json(self, status: int, payload: dict | list) -> None:
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        pass


if __name__ == "__main__":
    print(f"Fake Clerk on :{PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
