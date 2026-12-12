"""
Join links router: stubs until #178's implementation.

TODO(#178): every operation answers 501 until the implementation replaces this file. The routes exist now so the
contract's operations answer 401 without a token (scripts/check_release.sh), and so the routers are wired as they
will stay (app/main.py):
- `household_router`: a member's own household's link. Under `api_v1`, so it needs an active organization.
- `joining_router`: preview and accept, for someone opening a link. Under `api_v1_joining`, which checks the session
  token but needs no active organization. Nothing else may be added to it; tests/unit/test_auth.py fails if a route
  other than these two skips the organization check.
"""

from fastapi import APIRouter, HTTPException, status

household_router = APIRouter(prefix="/household/join-link", tags=["JoinLinks"])
joining_router = APIRouter(prefix="/join-links", tags=["JoinLinks"])


def _not_implemented() -> HTTPException:
    return HTTPException(status_code=status.HTTP_501_NOT_IMPLEMENTED, detail="Join links aren't built yet (#178).")


@household_router.get("", operation_id="getJoinLink")
async def get_join_link() -> None:
    raise _not_implemented()


@household_router.post("", operation_id="createJoinLink")
async def create_join_link() -> None:
    raise _not_implemented()


@household_router.delete("", operation_id="deleteJoinLink")
async def delete_join_link() -> None:
    raise _not_implemented()


@joining_router.post("/preview", operation_id="previewJoinLink")
async def preview_join_link() -> None:
    raise _not_implemented()


@joining_router.post("/accept", operation_id="acceptJoinLink")
async def accept_join_link() -> None:
    raise _not_implemented()
