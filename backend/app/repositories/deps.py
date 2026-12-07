"""FastAPI dependencies that provide repository instances bound to the request session."""

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.repositories.status import StatusRepository


def get_status_repository(
    session: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> StatusRepository:
    """Return a StatusRepository using the request's database session."""
    return StatusRepository(session)
