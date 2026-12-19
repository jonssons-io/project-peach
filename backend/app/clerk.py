"""
A small client for Clerk's Backend API (https://api.clerk.com/v1), authenticated with CLERK_SECRET_KEY.

Only what the API needs: read an organization, check a membership, add a member, and get a member's Google access
token for the dinner calendar. Services depend on
`ClerkClientProtocol`, so unit tests swap in a fake (app.dependency_overrides on `get_clerk_client`), and the local
compose stack points CLERK_API_URL at a fake Clerk (tests/integration/fake_clerk_service.py).

Every failure (no answer within the timeout, a 5xx, an answer we can't read, a refusal) is `ClerkError`, which the
services answer with 500 as the contract says. The secret key is sent only in the Authorization header and never
logged. Clerk's own error body is logged only by its codes, not its messages.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

logger = logging.getLogger(__name__)

DEFAULT_CLERK_API_URL = "https://api.clerk.com/v1"
TIMEOUT_SECONDS = 10.0
ADMIN_ROLE = "org:admin"
GOOGLE_PROVIDER = "oauth_google"
# Clerk answers 409 resource_locked while another request refreshes the same token; it asks for a retry after a while.
TOKEN_LOCKED_RETRIES = 3
TOKEN_LOCKED_WAIT_SECONDS = 0.5


class ClerkError(Exception):
    """Clerk couldn't be reached, refused, or answered something we can't read."""


@dataclass(frozen=True)
class ClerkOrganization:
    id: str
    name: str


@dataclass(frozen=True)
class GoogleToken:
    """A member's Google access token, and the scopes Google granted it. Never stored or logged."""

    token: str
    scopes: frozenset[str]


class ClerkClientProtocol(Protocol):
    async def get_organization(self, organization_id: str) -> ClerkOrganization | None:
        """The organization, or None if Clerk has no organization with that id."""
        ...

    async def is_member(self, organization_id: str, user_id: str) -> bool:
        """Whether the user is a member of the organization, in any role."""
        ...

    async def first_name(self, organization_id: str, user_id: str) -> str | None:
        """The member's first name, or None when they are not a member or Clerk has none. Never logged."""
        ...

    async def add_admin(self, organization_id: str, user_id: str) -> None:
        """Add the user to the organization as org:admin. Raises ClerkError if Clerk refuses, also for a member."""
        ...

    async def google_token(self, user_id: str) -> GoogleToken | None:
        """The user's Google access token, refreshed by Clerk if needed. None if the user has no Google account in
        Clerk, or Clerk can no longer get a token for it (access revoked)."""
        ...


def _error_codes(response: httpx.Response) -> str:
    """Clerk's error codes from an error body (`{"errors": [{"code": …}]}`), for the log."""
    try:
        errors = response.json().get("errors", [])
        codes = [str(e.get("code")) for e in errors if isinstance(e, dict)]
    except (ValueError, AttributeError):
        codes = []
    return ",".join(codes) or "none"


class HttpClerkClient:
    """ClerkClientProtocol over HTTP. A new connection per call: the API calls Clerk only when someone joins."""

    def __init__(self, *, secret_key: str, base_url: str = DEFAULT_CLERK_API_URL, timeout: float = TIMEOUT_SECONDS):
        self._secret_key = secret_key
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self.transport: httpx.AsyncBaseTransport | None = None  # tests set an httpx.MockTransport

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self._secret_key}", "Accept": "application/json"}
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url, timeout=self._timeout, headers=headers, transport=self.transport
            ) as client:
                return await client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            # The exception's type only: its text can include the request, which is harmless today but not worth it.
            logger.error("Clerk %s %s failed: %s", method, path, type(exc).__name__)
            raise ClerkError(f"Clerk {method} {path} failed") from None

    def _refused(self, method: str, path: str, response: httpx.Response) -> ClerkError:
        logger.error("Clerk %s %s answered %s (codes %s)", method, path, response.status_code, _error_codes(response))
        return ClerkError(f"Clerk {method} {path} answered {response.status_code}")

    @staticmethod
    def _json(response: httpx.Response) -> dict[str, Any]:
        try:
            body = response.json()
        except ValueError:
            raise ClerkError("Clerk answered something that isn't JSON") from None
        if not isinstance(body, dict):
            raise ClerkError("Clerk answered something that isn't a JSON object")
        return body

    async def get_organization(self, organization_id: str) -> ClerkOrganization | None:
        path = f"/organizations/{organization_id}"
        response = await self._request("GET", path)
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise self._refused("GET", path, response)
        body = self._json(response)
        org_id, name = body.get("id"), body.get("name")
        # The path also takes a slug; our ids are always org_…, but only an exact id match counts.
        if org_id != organization_id:
            return None
        if not isinstance(name, str):
            raise ClerkError("Clerk's organization has no name")
        return ClerkOrganization(id=org_id, name=name)

    async def is_member(self, organization_id: str, user_id: str) -> bool:
        path = f"/organizations/{organization_id}/memberships"
        response = await self._request("GET", path, params={"user_id": user_id, "limit": 10})
        if response.status_code != 200:
            raise self._refused("GET", path, response)
        data = self._json(response).get("data")
        if not isinstance(data, list):
            raise ClerkError("Clerk's membership list has no data")
        # Checked on our side too, so a filter Clerk ignored can never make someone a member.
        return any(
            isinstance(m, dict)
            and isinstance(m.get("public_user_data"), dict)
            and m["public_user_data"].get("user_id") == user_id
            for m in data
        )

    async def first_name(self, organization_id: str, user_id: str) -> str | None:
        path = f"/organizations/{organization_id}/memberships"
        response = await self._request("GET", path, params={"user_id": user_id, "limit": 10})
        if response.status_code != 200:
            raise self._refused("GET", path, response)
        data = self._json(response).get("data")
        if not isinstance(data, list):
            raise ClerkError("Clerk's membership list has no data")
        for member in data:
            user = member.get("public_user_data") if isinstance(member, dict) else None
            if isinstance(user, dict) and user.get("user_id") == user_id:
                name = user.get("first_name")
                return name if isinstance(name, str) else None
        return None

    async def add_admin(self, organization_id: str, user_id: str) -> None:
        path = f"/organizations/{organization_id}/memberships"
        response = await self._request("POST", path, json={"user_id": user_id, "role": ADMIN_ROLE})
        if response.status_code not in (200, 201):
            raise self._refused("POST", path, response)

    async def google_token(self, user_id: str) -> GoogleToken | None:
        path = f"/users/{user_id}/oauth_access_tokens/{GOOGLE_PROVIDER}"
        for attempt in range(TOKEN_LOCKED_RETRIES + 1):
            response = await self._request("GET", path)
            if response.status_code != 409 or attempt == TOKEN_LOCKED_RETRIES:
                break
            await asyncio.sleep(TOKEN_LOCKED_WAIT_SECONDS)
        if response.status_code in (400, 404, 422):
            # No such user, or no token Clerk can give: the Google account is gone or its refresh failed. Logged by
            # code only, so it can be told from a real Clerk problem.
            logger.warning(
                "Clerk has no Google token for %s (%s, codes %s)", user_id, response.status_code, _error_codes(response)
            )
            return None
        if response.status_code != 200:
            raise self._refused("GET", path, response)
        try:
            body = response.json()
        except ValueError:
            raise ClerkError("Clerk answered something that isn't JSON") from None
        if not isinstance(body, list):
            raise ClerkError("Clerk's OAuth token answer isn't a list")
        for item in body:
            if isinstance(item, dict) and isinstance(item.get("token"), str) and item["token"]:
                scopes = item.get("scopes")
                return GoogleToken(
                    token=item["token"],
                    scopes=frozenset(str(s) for s in scopes) if isinstance(scopes, list) else frozenset(),
                )
        return None
