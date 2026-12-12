"""The HTTP errors services raise. app/main.py turns each into Problem JSON."""

from __future__ import annotations

from collections.abc import Awaitable
from typing import TypeVar

from fastapi import HTTPException, status

from app.generated.models import ProblemCode
from app.problems import ProblemError
from app.repositories.protocols import DuplicateNameError

T = TypeVar("T")


def unprocessable(detail: str, *, code: ProblemCode | None = None) -> HTTPException:
    """422. Give a code only where the contract's operation names one."""
    if code is None:
        return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail)
    return ProblemError(status.HTTP_422_UNPROCESSABLE_CONTENT, detail, code)


def not_found(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)


def conflict(detail: str, *, code: ProblemCode) -> HTTPException:
    """409. The contract gives every 409 a code, so one is required."""
    return ProblemError(status.HTTP_409_CONFLICT, detail, code)


async def save_named(save: Awaitable[T | None], *, duplicate: str, missing: str | None = None) -> T:
    """Await a save that can clash on a household-unique name: 409 duplicateName with `duplicate`, or 404 with
    `missing` if None."""
    try:
        saved = await save
    except DuplicateNameError:
        raise conflict(duplicate, code=ProblemCode.DUPLICATE_NAME) from None
    if saved is None:
        if missing is None:
            raise AssertionError("A save without a 404 returned nothing.")
        raise not_found(missing)
    return saved


def not_implemented() -> HTTPException:
    """501 for a stub route: an operation the contract already has, before its implementation lands.

    A contract PR that adds operations adds a stub for each on the api_v1 router, so the operation answers 401 without
    a token (scripts/check_release.sh) and 501 with one, rather than 404. The implementation PR replaces the stub.
    """
    return HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail="Not implemented yet.")
