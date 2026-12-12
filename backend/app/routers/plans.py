"""
Plans router: stubs until #58's implementation.

TODO(#58): every operation answers 501 until the implementation replaces this file. The routes exist now so the
contract's operations answer 401 without a token (scripts/check_release.sh). They are on the api_v1 router, so they
need an active organization, as they will.
"""

from fastapi import APIRouter

from app.services.errors import not_implemented

router = APIRouter(prefix="/plans", tags=["Plans"])


@router.post("", operation_id="createPlan")
async def create_plan() -> None:
    raise not_implemented()


@router.get("/current", operation_id="getCurrentPlans")
async def get_current_plans() -> None:
    raise not_implemented()


@router.delete("/{planId}", operation_id="deletePlan")
async def delete_plan() -> None:
    raise not_implemented()


@router.post("/{planId}/confirm", operation_id="confirmPlan")
async def confirm_plan() -> None:
    raise not_implemented()
