"""
The current household: the active Clerk organization of the request's session token.

Every route under /api/v1 depends on `get_current_household` (through the `api_v1` router in app/main.py), so a
request without an active organization never reaches a route, and the household's row exists before any route
writes data that refers to it. A route that reads or writes household data takes `CurrentHousehold` and passes
`household.id` to its service, which scopes every query by `household_id`. The household is never taken from
the request body, path or query.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from app.auth import ActiveOrganization, get_active_organization
from app.services.deps import get_household_service
from app.services.household import Household, HouseholdService

__all__ = ["CurrentHousehold", "Household", "get_current_household"]


async def get_current_household(
    organization: Annotated[ActiveOrganization, Depends(get_active_organization)],
    service: Annotated[HouseholdService, Depends(get_household_service)],
) -> Household:
    """FastAPI dependency: the request's household. 401 without a valid token, 403 without an active organization."""
    return await service.get_or_create(organization)


CurrentHousehold = Annotated[Household, Depends(get_current_household)]
