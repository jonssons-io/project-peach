"""HouseholdService: the household is the active Clerk organization, and its row is created on first sight."""

from unittest.mock import AsyncMock, MagicMock

from app.auth import ActiveOrganization
from app.services.household import Household, HouseholdService


async def test_get_or_create_ensures_the_row_and_returns_the_household():
    repo = MagicMock()
    repo.ensure = AsyncMock(return_value=None)
    service = HouseholdService(repo)

    household = await service.get_or_create(ActiveOrganization(org_id="org_1", user_id="user_1", role="admin"))

    assert household == Household(id="org_1", user_id="user_1")
    repo.ensure.assert_awaited_once_with("org_1")


async def test_delete_deletes_through_the_repository_and_says_whether_there_was_one():
    repo = MagicMock()
    repo.delete = AsyncMock(side_effect=[True, False])
    service = HouseholdService(repo)

    assert await service.delete("org_1") is True
    assert await service.delete("org_1") is False
    assert repo.delete.await_count == 2
