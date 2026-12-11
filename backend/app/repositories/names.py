"""Shared SQL helpers for household-unique names (store categories and ingredients, 005-ingredients)."""

from __future__ import annotations

from sqlalchemy import Executable, Row
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.protocols import DuplicateNameError

# Deterministic Swedish ICU collation, for sorting names A–Ö (å, ä, ö after z). Uniqueness uses swedish_ci instead.
SORT_COLLATION = "sv-x-icu"


async def execute_unique(session: AsyncSession, stmt: Executable, name_index: str) -> Row | None:
    """Run a statement that returns at most one row, turning a clash on the name index into DuplicateNameError.

    It runs in a savepoint, so a duplicate rolls back only this statement and the request can still answer 409.
    """
    try:
        async with session.begin_nested():
            return (await session.execute(stmt)).one_or_none()
    except IntegrityError as exc:
        if is_unique_violation(exc, name_index):
            raise DuplicateNameError from exc
        raise


def is_unique_violation(exc: IntegrityError, constraint: str) -> bool:
    """Whether the database refused the statement because of this unique index (asyncpg's UniqueViolationError)."""
    cause = getattr(exc.orig, "__cause__", None)
    return getattr(cause, "sqlstate", None) == "23505" and getattr(cause, "constraint_name", None) == constraint
