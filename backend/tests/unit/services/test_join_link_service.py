"""JoinLinkService's rules, with an in-memory repository and a fake Clerk."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException

from app.repositories.protocols import StoredJoinLink
from app.services.join_links import CLERK_UNAVAILABLE, UNKNOWN_JOIN_LINK, JoinLinkService, hash_token, new_token
from tests.clerk_helpers import FakeClerk

ORG = "org_household"
JOINER = "user_joiner"
MEMBER = "user_member"


@dataclass
class Row:
    token_hash: bytes
    created_by: str
    expires_at: datetime
    used_by: str | None = None


class MemoryJoinLinks:
    """JoinLinkRepositoryProtocol in memory, with a clock the tests move."""

    def __init__(self) -> None:
        self.rows: dict[str, Row] = {}
        self.now = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)
        self.locked: list[bytes] = []

    def _works(self, row: Row) -> bool:
        return row.used_by is None and row.expires_at > self.now

    async def replace(self, *, household_id: str, user_id: str, token_hash: bytes) -> datetime:
        self.rows[household_id] = Row(token_hash, user_id, self.now + timedelta(days=7))
        return self.rows[household_id].expires_at

    async def get_working_for_household(self, household_id: str) -> StoredJoinLink | None:
        row = self.rows.get(household_id)
        return StoredJoinLink(household_id, row.token_hash, row.expires_at) if row and self._works(row) else None

    async def get_working(self, token_hash: bytes, *, lock: bool) -> StoredJoinLink | None:
        if lock:
            self.locked.append(token_hash)
        for household_id, row in self.rows.items():
            if row.token_hash == token_hash and self._works(row):
                return StoredJoinLink(household_id, row.token_hash, row.expires_at)
        return None

    async def mark_used(self, *, household_id: str, user_id: str) -> None:
        self.rows[household_id].used_by = user_id

    async def delete(self, household_id: str) -> None:
        self.rows.pop(household_id, None)


@pytest.fixture
def repo() -> MemoryJoinLinks:
    return MemoryJoinLinks()


@pytest.fixture
def clerk() -> FakeClerk:
    return FakeClerk(organizations={ORG: "Jonssons"}, members={(ORG, MEMBER)})


@pytest.fixture
def service(repo, clerk) -> JoinLinkService:
    return JoinLinkService(repo, clerk)


async def _not_found(call) -> HTTPException:
    with pytest.raises(HTTPException) as caught:
        await call
    assert caught.value.status_code == 404
    return caught.value


# ── Tokens ──────────────────────────────────────────────


def test_tokens_are_43_url_safe_characters_of_256_random_bits():
    tokens = {new_token() for _ in range(200)}

    assert len(tokens) == 200
    assert all(re.fullmatch(r"[A-Za-z0-9_-]{43}", token) for token in tokens)


async def test_only_the_sha256_of_the_token_is_stored(service, repo):
    link = await service.create(ORG, MEMBER)

    assert repo.rows[ORG].token_hash == hashlib.sha256(link.token.encode()).digest()
    assert link.token.encode() not in repo.rows[ORG].token_hash


# ── A member's link ─────────────────────────────────────


async def test_create_returns_the_token_once_and_get_never_does(service):
    made = await service.create(ORG, MEMBER)
    read = await service.get(ORG)

    assert made.expires_at == datetime(2026, 12, 19, 10, 0, tzinfo=UTC)
    assert read.model_dump(by_alias=True) == {"expiresAt": made.expires_at}


async def test_a_new_link_replaces_the_old_one(service):
    old = await service.create(ORG, MEMBER)
    new = await service.create(ORG, MEMBER)

    assert old.token != new.token
    await _not_found(service.preview(old.token))
    assert (await service.preview(new.token)).household_name == "Jonssons"


async def test_a_turned_off_link_is_gone(service):
    made = await service.create(ORG, MEMBER)

    await service.delete(ORG)

    await _not_found(service.get(ORG))
    await _not_found(service.preview(made.token))
    await _not_found(service.accept(made.token, JOINER))


async def test_turning_off_when_there_is_no_link_is_fine(service):
    await service.delete(ORG)


async def test_get_without_a_link_is_404(service):
    error = await _not_found(service.get(ORG))
    assert error.detail == "The household has no join link."


# ── Preview ─────────────────────────────────────────────


async def test_preview_shows_the_household_name_and_expiry_and_uses_nothing(service, repo, clerk):
    made = await service.create(ORG, MEMBER)

    preview = await service.preview(made.token)

    assert preview.model_dump(by_alias=True) == {
        "organizationId": ORG,
        "householdName": "Jonssons",
        "expiresAt": made.expires_at,
    }
    assert repo.rows[ORG].used_by is None
    assert repo.locked == []
    assert clerk.added == []


@pytest.mark.parametrize("token", ["", "x", "not-a-token", "A" * 43, "A" * 200])
async def test_unknown_tokens_are_404_with_one_answer(service, token):
    await service.create(ORG, MEMBER)

    for call in (service.preview(token), service.accept(token, JOINER)):
        error = await _not_found(call)
        assert error.detail == UNKNOWN_JOIN_LINK


async def test_an_organization_deleted_in_clerk_makes_the_link_404(service, clerk):
    made = await service.create(ORG, MEMBER)
    del clerk.organizations[ORG]

    await _not_found(service.preview(made.token))
    await _not_found(service.accept(made.token, JOINER))
    assert clerk.added == []


# ── Expiry ──────────────────────────────────────────────


async def test_a_link_works_for_7_days(service, repo):
    made = await service.create(ORG, MEMBER)

    repo.now += timedelta(days=7) - timedelta(seconds=1)
    assert (await service.preview(made.token)).household_name == "Jonssons"

    repo.now += timedelta(seconds=1)
    for call in (service.get(ORG), service.preview(made.token), service.accept(made.token, JOINER)):
        await _not_found(call)


# ── Accept ──────────────────────────────────────────────


async def test_accept_adds_the_caller_as_admin_and_uses_the_link_up(service, repo, clerk):
    made = await service.create(ORG, MEMBER)

    joined = await service.accept(made.token, JOINER)

    assert joined.model_dump(by_alias=True) == {"organizationId": ORG, "householdName": "Jonssons"}
    assert clerk.added == [(ORG, JOINER)]
    assert repo.rows[ORG].used_by == JOINER
    assert repo.locked == [hash_token(made.token)]


async def test_a_link_works_once(service, clerk):
    made = await service.create(ORG, MEMBER)
    await service.accept(made.token, JOINER)

    for call in (service.get(ORG), service.preview(made.token), service.accept(made.token, "user_third")):
        await _not_found(call)
    assert clerk.added == [(ORG, JOINER)]


async def test_the_joiner_accepting_again_after_the_link_is_used_is_404(service):
    made = await service.create(ORG, MEMBER)
    await service.accept(made.token, JOINER)

    await _not_found(service.accept(made.token, JOINER))


async def test_an_existing_member_gets_200_and_the_link_is_not_used_up(service, repo, clerk):
    made = await service.create(ORG, MEMBER)

    joined = await service.accept(made.token, MEMBER)

    assert joined.organization_id == ORG
    assert clerk.added == []
    assert repo.rows[ORG].used_by is None
    await service.accept(made.token, JOINER)
    assert clerk.added == [(ORG, JOINER)]


async def test_clerk_down_is_500_and_the_link_still_works(service, repo, clerk):
    made = await service.create(ORG, MEMBER)
    clerk.down = True

    for call in (service.preview(made.token), service.accept(made.token, JOINER)):
        with pytest.raises(HTTPException) as caught:
            await call
        assert caught.value.status_code == 500
        assert caught.value.detail == CLERK_UNAVAILABLE
    assert repo.rows[ORG].used_by is None


async def test_clerk_refusing_to_add_is_500_and_the_link_still_works(service, repo, clerk):
    made = await service.create(ORG, MEMBER)
    clerk.refuse_add = True

    with pytest.raises(HTTPException) as caught:
        await service.accept(made.token, JOINER)

    assert caught.value.status_code == 500
    assert repo.rows[ORG].used_by is None


async def test_an_add_whose_answer_was_lost_still_joins_and_uses_the_link(service, repo, clerk):
    # Clerk added the member but the answer never arrived: asking again finds the membership, so it's a success.
    made = await service.create(ORG, MEMBER)
    clerk.add_then_fail = True

    joined = await service.accept(made.token, JOINER)

    assert joined.organization_id == ORG
    assert repo.rows[ORG].used_by == JOINER


async def test_each_household_has_its_own_link(service, clerk):
    clerk.organizations["org_other"] = "Grannarna"
    ours = await service.create(ORG, MEMBER)
    theirs = await service.create("org_other", "user_neighbour")

    assert (await service.preview(ours.token)).household_name == "Jonssons"
    assert (await service.preview(theirs.token)).household_name == "Grannarna"
    await service.delete("org_other")
    assert (await service.preview(ours.token)).household_name == "Jonssons"
