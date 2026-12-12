"""Household service — the signed-in user's household, created on its first request and deleted with its data."""

from __future__ import annotations

from dataclasses import dataclass

from app.auth import ActiveOrganization
from app.repositories.protocols import HouseholdRepositoryProtocol


@dataclass(frozen=True)
class Household:
    """The signed-in user's household. `id` is the Clerk organization id and the `households` primary key."""

    id: str
    user_id: str


class HouseholdService:
    def __init__(self, household_repo: HouseholdRepositoryProtocol) -> None:
        self._household_repo = household_repo

    async def get_or_create(self, organization: ActiveOrganization) -> Household:
        """The household of this Clerk organization. Its row is created the first time it's seen."""
        await self._household_repo.ensure(organization.org_id)
        return Household(id=organization.org_id, user_id=organization.user_id)

    async def delete(self, household_id: str) -> bool:
        """
        Delete the household and everything it owns, for good. False, with nothing changed, if there is no such
        household: it never made a request, or it was deleted already.
        """
        return await self._household_repo.delete(household_id)
