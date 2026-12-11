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
