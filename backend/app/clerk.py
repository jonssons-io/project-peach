"""
A small client for Clerk's Backend API (https://api.clerk.com/v1), authenticated with CLERK_SECRET_KEY.

Only what the API needs: read an organization, check a membership, and add a member. Services depend on
`ClerkClientProtocol`, so unit tests swap in a fake (app.dependency_overrides on `get_clerk_client`), and the local
compose stack points CLERK_API_URL at a fake Clerk (tests/integration/fake_clerk_service.py).

Every failure (no answer within the timeout, a 5xx, an answer we can't read, a refusal) is `ClerkError`, which the
services answer with 500 as the contract says. The secret key is sent only in the Authorization header and never
logged. Clerk's own error body is logged only by its codes, not its messages.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

logger = logging.getLogger(__name__)

DEFAULT_CLERK_API_URL = "https://api.clerk.com/v1"
TIMEOUT_SECONDS = 10.0
ADMIN_ROLE = "org:admin"


class ClerkError(Exception):
    """Clerk couldn't be reached, refused, or answered something we can't read."""


@dataclass(frozen=True)
class ClerkOrganization:
    id: str
    name: str


class ClerkClientProtocol(Protocol):
    async def get_organization(self, organization_id: str) -> ClerkOrganization | None:
        """The organization, or None if Clerk has no organization with that id."""
        ...

    async def is_member(self, organization_id: str, user_id: str) -> bool:
        """Whether the user is a member of the organization, in any role."""
        ...

    async def add_admin(self, organization_id: str, user_id: str) -> None:
        """Add the user to the organization as org:admin. Raises ClerkError if Clerk refuses, also for a member."""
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

    async def add_admin(self, organization_id: str, user_id: str) -> None:
        path = f"/organizations/{organization_id}/memberships"
        response = await self._request("POST", path, json={"user_id": user_id, "role": ADMIN_ROLE})
        if response.status_code not in (200, 201):
            raise self._refused("POST", path, response)
