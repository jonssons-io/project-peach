"""A fake Clerk behind ClerkClientProtocol, for unit tests. It keeps organizations and memberships in memory."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.clerk import ClerkError, ClerkOrganization, GoogleToken

CALENDAR_SCOPES = frozenset(
    {
        "https://www.googleapis.com/auth/calendar.events",
        "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
    }
)


@dataclass
class FakeClerk:
    organizations: dict[str, str] = field(default_factory=dict)  # id → name
    members: set[tuple[str, str]] = field(default_factory=set)  # (organization id, user id)
    down: bool = False  # every call raises ClerkError, like a timeout
    refuse_add: bool = False  # add_admin raises ClerkError, like a 4xx
    add_then_fail: bool = False  # add_admin adds the member, then raises, like an answer lost on the way back
    added: list[tuple[str, str]] = field(default_factory=list)
    # user id → their Google token's scopes. A user not here has no Google account in Clerk.
    google_scopes: dict[str, frozenset[str]] = field(default_factory=dict)
    first_names: dict[str, str] = field(default_factory=dict)  # user id → first name
    first_name_calls: int = 0

    def connect_google(self, user_id: str, scopes: frozenset[str] = CALENDAR_SCOPES) -> str:
        """Give the user a Google account with these scopes; returns their token, `gtoken:<user id>`."""
        self.google_scopes[user_id] = scopes
        return f"gtoken:{user_id}"

    def _check(self) -> None:
        if self.down:
            raise ClerkError("Clerk is down")

    async def get_organization(self, organization_id: str) -> ClerkOrganization | None:
        self._check()
        name = self.organizations.get(organization_id)
        return None if name is None else ClerkOrganization(id=organization_id, name=name)

    async def is_member(self, organization_id: str, user_id: str) -> bool:
        self._check()
        return (organization_id, user_id) in self.members

    async def first_name(self, organization_id: str, user_id: str) -> str | None:
        self._check()
        self.first_name_calls += 1
        return self.first_names.get(user_id) if (organization_id, user_id) in self.members else None

    async def add_admin(self, organization_id: str, user_id: str) -> None:
        self._check()
        if self.refuse_add:
            raise ClerkError("Clerk refused")
        self.members.add((organization_id, user_id))
        self.added.append((organization_id, user_id))
        if self.add_then_fail:
            raise ClerkError("timed out reading the answer")

    async def google_token(self, user_id: str) -> GoogleToken | None:
        self._check()
        scopes = self.google_scopes.get(user_id)
        return None if scopes is None else GoogleToken(token=f"gtoken:{user_id}", scopes=scopes)
