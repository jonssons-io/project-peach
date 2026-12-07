"""FastAPI dependencies that provide service instances."""

from typing import Annotated

from fastapi import Depends

from app.repositories.deps import get_status_repository
from app.repositories.protocols import StatusRepositoryProtocol
from app.services.status import StatusService


def get_status_service(
    status_repo: Annotated[StatusRepositoryProtocol, Depends(get_status_repository)],
) -> StatusService:
    """Return StatusService with its repository bound to the request session."""
    return StatusService(status_repo)
