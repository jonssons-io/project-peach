"""Plans router — thin HTTP layer delegating to PlanService."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Response, status

from app.api_types import ApiDate
from app.generated.models import CurrentPlans, Plan, PlanDaySideInput, PlanInput
from app.household import CurrentHousehold
from app.services.deps import get_plan_service
from app.services.errors import not_implemented
from app.services.plans import PlanService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/plans", tags=["Plans"])

Service = Annotated[PlanService, Depends(get_plan_service)]
PlanId = Annotated[UUID, Path(alias="planId")]
PlanDate = Annotated[ApiDate, Path(alias="date")]


@router.post("", operation_id="createPlan", response_model=Plan, status_code=status.HTTP_201_CREATED)
async def create_plan(body: PlanInput, household: CurrentHousehold, service: Service) -> Plan:
    plan = await service.create(household, body)
    logger.info("createPlan | household=%s id=%s", household.id, plan.id)
    return plan


@router.get("/current", operation_id="getCurrentPlans", response_model=CurrentPlans)
async def get_current_plans(household: CurrentHousehold, service: Service) -> CurrentPlans:
    return await service.current(household)


@router.get("/length-suggestion", operation_id="getPlanLengthSuggestion")
async def get_plan_length_suggestion() -> None:
    # TODO(#74): a stub until the implementation, so the operation answers 401 without a token
    # (scripts/check_release.sh) and 501 with one.
    raise not_implemented()


@router.delete(
    "/{planId}",
    operation_id="deletePlan",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
async def delete_plan(plan_id: PlanId, household: CurrentHousehold, service: Service) -> Response:
    await service.delete(household, plan_id)
    logger.info("deletePlan | household=%s id=%s", household.id, plan_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{planId}/confirm", operation_id="confirmPlan", response_model=Plan)
async def confirm_plan(plan_id: PlanId, household: CurrentHousehold, service: Service) -> Plan:
    plan = await service.confirm(household, plan_id)
    logger.info("confirmPlan | household=%s id=%s", household.id, plan_id)
    return plan


@router.put("/{planId}/days/{date}/side", operation_id="setPlanDaySide", response_model=Plan)
async def set_plan_day_side(
    plan_id: PlanId, day: PlanDate, body: PlanDaySideInput, household: CurrentHousehold, service: Service
) -> Plan:
    plan = await service.set_side(household, plan_id, day, body)
    logger.info("setPlanDaySide | household=%s id=%s date=%s", household.id, plan_id, day.isoformat())
    return plan
