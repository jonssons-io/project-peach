"""FastAPI dependencies that provide service instances."""

from typing import Annotated

from fastapi import Depends

from app.repositories.deps import get_household_repository, get_status_repository
from app.repositories.protocols import HouseholdRepositoryProtocol, StatusRepositoryProtocol
from app.services.household import HouseholdService
from app.services.status import StatusService


def get_status_service(
    status_repo: Annotated[StatusRepositoryProtocol, Depends(get_status_repository)],
) -> StatusService:
    """Return StatusService with its repository bound to the request session."""
    return StatusService(status_repo)


def get_household_service(
    household_repo: Annotated[HouseholdRepositoryProtocol, Depends(get_household_repository)],
) -> HouseholdService:
    """Return HouseholdService with its repository bound to the request session."""
    return HouseholdService(household_repo)
