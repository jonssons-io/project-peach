"""
Join link service — the rules for joining an existing household with a link (#178).

A household has at most one link. It works for 7 days and once. Its token is 256 random bits from `secrets`, shown
only in the answer that makes it: the database keeps only its SHA-256, so a database dump or a log of SQL parameters
can't be turned into a working link. The token is never logged.

Preview and accept are the only operations without an active organization (app/main.py). They read nothing of the
caller's own household: only the link, found by its token's hash, and the Clerk organization it belongs to.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets

from fastapi import HTTPException, status

from app.clerk import ClerkClientProtocol, ClerkError, ClerkOrganization
from app.generated.models import JoinedHousehold, JoinLink, JoinLinkPreview, NewJoinLink
from app.repositories.protocols import JoinLinkRepositoryProtocol, StoredJoinLink
from app.services.errors import not_found

logger = logging.getLogger(__name__)

TOKEN_BYTES = 32  # 256 bits; token_urlsafe makes 43 characters of A–Z, a–z, 0–9, - and _
NO_JOIN_LINK = "The household has no join link."
UNKNOWN_JOIN_LINK = "This join link doesn't work. Ask for a new one."
CLERK_UNAVAILABLE = "Couldn't reach the sign-in service. Try again."


def new_token() -> str:
    return secrets.token_urlsafe(TOKEN_BYTES)


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode("utf-8")).digest()


def _clerk_failed() -> HTTPException:
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=CLERK_UNAVAILABLE)


class JoinLinkService:
    def __init__(self, join_link_repo: JoinLinkRepositoryProtocol, clerk: ClerkClientProtocol) -> None:
        self._repo = join_link_repo
        self._clerk = clerk

    # ── A member's own household (active organization needed) ──

    async def get(self, household_id: str) -> JoinLink:
        link = await self._repo.get_working_for_household(household_id)
        if link is None:
            raise not_found(NO_JOIN_LINK)
        return JoinLink(expiresAt=link.expires_at)

    async def create(self, household_id: str, user_id: str) -> NewJoinLink:
        token = new_token()
        expires_at = await self._repo.replace(household_id=household_id, user_id=user_id, token_hash=hash_token(token))
        return NewJoinLink(token=token, expiresAt=expires_at)

    async def delete(self, household_id: str) -> None:
        await self._repo.delete(household_id)

    # ── Opening a link (no active organization needed) ──

    async def _working(self, token: str, *, lock: bool) -> StoredJoinLink:
        """The working link with this token, or 404 for every other token, whatever the reason."""
        token_hash = hash_token(token)
        link = await self._repo.get_working(token_hash, lock=lock)
        # The lookup is by the hash, which an attacker can't steer, so its timing says nothing about the token. The
        # constant-time compare is a second check that the row really is this token's.
        if link is None or not hmac.compare_digest(link.token_hash, token_hash):
            raise not_found(UNKNOWN_JOIN_LINK)
        return link

    async def _organization(self, link: StoredJoinLink) -> ClerkOrganization:
        try:
            organization = await self._clerk.get_organization(link.household_id)
        except ClerkError:
            raise _clerk_failed() from None
        if organization is None:
            # Deleted in Clerk; the organization.deleted webhook deletes the household and its link.
            raise not_found(UNKNOWN_JOIN_LINK)
        return organization

    async def preview(self, token: str) -> JoinLinkPreview:
        link = await self._working(token, lock=False)
        organization = await self._organization(link)
        return JoinLinkPreview(
            organizationId=organization.id, householdName=organization.name, expiresAt=link.expires_at
        )

    async def accept(self, token: str, user_id: str) -> JoinedHousehold:
        """
        Add the caller to the link's organization as org:admin and use the link up.

        The link's row stays locked from the lookup until the request's transaction commits, Clerk call included, so
        a second accept, a replace or a delete of the same link waits for this one and then finds it used or gone. If
        Clerk fails, nothing is written and the link still works.
        """
        link = await self._working(token, lock=True)
        organization = await self._organization(link)
        joined = JoinedHousehold(organizationId=organization.id, householdName=organization.name)
        try:
            if await self._clerk.is_member(organization.id, user_id):
                logger.info("acceptJoinLink | user=%s already in household=%s", user_id, organization.id)
                return joined
            try:
                await self._clerk.add_admin(organization.id, user_id)
            except ClerkError:
                # Clerk documents no code for "already a member", so ask again: if the user is a member now (added
                # some other way meanwhile), it's the same success. Otherwise it is a real failure.
                if not await self._clerk.is_member(organization.id, user_id):
                    raise
        except ClerkError:
            raise _clerk_failed() from None
        await self._repo.mark_used(household_id=link.household_id, user_id=user_id)
        logger.info("acceptJoinLink | user=%s joined household=%s", user_id, organization.id)
        return joined
