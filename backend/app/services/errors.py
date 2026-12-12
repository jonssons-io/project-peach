"""The HTTP errors services raise. app/main.py turns each into Problem JSON."""

from __future__ import annotations

from collections.abc import Awaitable
from typing import TypeVar

from fastapi import HTTPException, status

from app.repositories.protocols import DuplicateNameError

T = TypeVar("T")


def unprocessable(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail)


def not_found(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)


def conflict(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


async def save_named(save: Awaitable[T | None], *, duplicate: str, missing: str | None = None) -> T:
    """Await a save that can clash on a household-unique name: 409 with `duplicate`, or 404 with `missing` if None."""
    try:
        saved = await save
    except DuplicateNameError:
        raise conflict(duplicate) from None
    if saved is None:
        if missing is None:
            raise AssertionError("A save without a 404 returned nothing.")
        raise not_found(missing)
    return saved
