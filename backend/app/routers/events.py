"""
Events router: stubs until #60's implementation.

TODO(#60): every operation answers 501 until the implementation replaces this file. The routes exist now so the
contract's operations answer 401 without a token (scripts/check_release.sh). They are on the api_v1 router, so they
need an active organization, as they will.
"""

from fastapi import APIRouter

from app.services.errors import not_implemented

router = APIRouter(prefix="/events", tags=["Events"])


@router.get("", operation_id="listEvents")
async def list_events() -> None:
    raise not_implemented()


@router.post("", operation_id="createEvent")
async def create_event() -> None:
    raise not_implemented()


@router.put("/{eventId}", operation_id="updateEvent")
async def update_event() -> None:
    raise not_implemented()


@router.delete("/{eventId}", operation_id="deleteEvent")
async def delete_event() -> None:
    raise not_implemented()
