"""Plans router — thin HTTP layer delegating to PlanService."""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Response, status

from app.api_types import ApiDate
from app.generated.models import (
    ClearPlansChanges,
    ConfirmPlanChanges,
    CurrentPlans,
    CurrentPlansWithUnusedBought,
    Plan,
    PlanDay,
    PlanDayDinnerInput,
    PlanDayExtraInput,
    PlanDaySidesInput,
    PlanDayWithUnusedBought,
    PlanInput,
    PlanLengthSuggestion,
    PlanSwap,
    PlanWithUnusedBought,
    SlotCandidate,
    StartPlanChanges,
    UnusedBoughtAnswer,
)
from app.household import CurrentHousehold
from app.services.deps import get_plan_service
from app.services.errors import not_implemented
from app.services.plans import PlanService
from app.unused_bought import attach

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


@router.post("/current/clear", operation_id="clearCurrentPlans", response_model=CurrentPlansWithUnusedBought)
async def clear_current_plans(household: CurrentHousehold, service: Service) -> CurrentPlansWithUnusedBought:
    plans, unused = await service.watched(household.id, lambda: service.clear(household))
    logger.info("clearCurrentPlans | household=%s", household.id)
    return attach(CurrentPlansWithUnusedBought, plans, unused)


@router.get("/current/clear-changes", operation_id="getClearPlansChanges", response_model=ClearPlansChanges)
async def get_clear_plans_changes(household: CurrentHousehold) -> ClearPlansChanges:
    raise not_implemented()  # TODO(#435): the implementation replaces the stub


@router.get("/start-changes", operation_id="getStartPlanChanges", response_model=StartPlanChanges)
async def get_start_plan_changes(
    household: CurrentHousehold,
    first_day: Annotated[ApiDate, Query(alias="firstDay")],
    last_day: Annotated[ApiDate, Query(alias="lastDay")],
) -> StartPlanChanges:
    raise not_implemented()  # TODO(#435): the implementation replaces the stub


@router.get("/length-suggestion", operation_id="getPlanLengthSuggestion", response_model=PlanLengthSuggestion)
async def get_plan_length_suggestion(household: CurrentHousehold, service: Service) -> PlanLengthSuggestion:
    return await service.suggest_length(household)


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


@router.post("/{planId}/confirm", operation_id="confirmPlan", response_model=PlanWithUnusedBought)
async def confirm_plan(plan_id: PlanId, household: CurrentHousehold, service: Service) -> PlanWithUnusedBought:
    plan, unused = await service.watched(household.id, lambda: service.confirm(household, plan_id))
    logger.info("confirmPlan | household=%s id=%s", household.id, plan_id)
    return attach(PlanWithUnusedBought, plan, unused)


@router.get("/{planId}/confirm-changes", operation_id="getConfirmPlanChanges", response_model=ConfirmPlanChanges)
async def get_confirm_plan_changes(plan_id: PlanId, household: CurrentHousehold) -> ConfirmPlanChanges:
    raise not_implemented()  # TODO(#435): the implementation replaces the stub


@router.put("/{planId}/days/{date}/sides", operation_id="setPlanDaySides", response_model=PlanWithUnusedBought)
async def set_plan_day_sides(
    plan_id: PlanId, day: PlanDate, body: PlanDaySidesInput, household: CurrentHousehold, service: Service
) -> PlanWithUnusedBought:
    plan, unused = await service.watched(household.id, lambda: service.set_sides(household, plan_id, day, body))
    logger.info(
        "setPlanDaySides | household=%s id=%s date=%s sides=%d",
        household.id,
        plan_id,
        day.isoformat(),
        len(body.sides),
    )
    return attach(PlanWithUnusedBought, plan, unused)


@router.post("/{planId}/swap", operation_id="swapPlanDays", response_model=PlanWithUnusedBought)
async def swap_plan_days(
    plan_id: PlanId, body: PlanSwap, household: CurrentHousehold, service: Service
) -> PlanWithUnusedBought:
    plan, unused = await service.watched(household.id, lambda: service.swap(household, plan_id, body))
    logger.info(
        "swapPlanDays | household=%s id=%s from=%s to=%s",
        household.id,
        plan_id,
        body.from_.isoformat(),
        body.to.isoformat(),
    )
    return attach(PlanWithUnusedBought, plan, unused)


@router.post("/{planId}/days/{date}/reroll", operation_id="rerollPlanDay", response_model=PlanWithUnusedBought)
async def reroll_plan_day(
    plan_id: PlanId, day: PlanDate, household: CurrentHousehold, service: Service
) -> PlanWithUnusedBought:
    plan, unused = await service.watched(household.id, lambda: service.reroll(household, plan_id, day))
    logger.info("rerollPlanDay | household=%s id=%s date=%s", household.id, plan_id, day.isoformat())
    return attach(PlanWithUnusedBought, plan, unused)


@router.delete("/{planId}/days/{date}/dinner", operation_id="clearPlanDayDinner", response_model=PlanWithUnusedBought)
async def clear_plan_day_dinner(
    plan_id: PlanId, day: PlanDate, household: CurrentHousehold, service: Service
) -> PlanWithUnusedBought:
    plan, unused = await service.watched(household.id, lambda: service.clear_dinner(household, plan_id, day))
    logger.info("clearPlanDayDinner | household=%s id=%s date=%s", household.id, plan_id, day.isoformat())
    return attach(PlanWithUnusedBought, plan, unused)


@router.get("/{planId}/days/{date}/candidates", operation_id="listSlotCandidates", response_model=list[SlotCandidate])
async def list_slot_candidates(
    plan_id: PlanId,
    day: PlanDate,
    household: CurrentHousehold,
    service: Service,
    protein: Annotated[str | None, Query()] = None,
) -> list[SlotCandidate]:
    return await service.candidates(household, plan_id, day, protein)


@router.put("/{planId}/days/{date}/dinner", operation_id="setPlanDayDinner", response_model=PlanWithUnusedBought)
async def set_plan_day_dinner(
    plan_id: PlanId, day: PlanDate, body: PlanDayDinnerInput, household: CurrentHousehold, service: Service
) -> PlanWithUnusedBought:
    plan, unused = await service.watched(household.id, lambda: service.set_dinner(household, plan_id, day, body))
    logger.info("setPlanDayDinner | household=%s id=%s date=%s", household.id, plan_id, day.isoformat())
    return attach(PlanWithUnusedBought, plan, unused)


@router.put("/{planId}/days/{date}/extra", operation_id="setPlanDayExtra", response_model=PlanWithUnusedBought)
async def set_plan_day_extra(
    plan_id: PlanId, day: PlanDate, body: PlanDayExtraInput, household: CurrentHousehold, service: Service
) -> PlanWithUnusedBought:
    plan, unused = await service.watched(household.id, lambda: service.set_extra(household, plan_id, day, body))
    logger.info(
        "setPlanDayExtra | household=%s id=%s date=%s use=%s", household.id, plan_id, day.isoformat(), body.root.use
    )
    return attach(PlanWithUnusedBought, plan, unused)


@router.get("/days", operation_id="listPlanDays", response_model=list[PlanDay])
async def list_plan_days(
    household: CurrentHousehold,
    service: Service,
    from_: Annotated[ApiDate, Query(alias="from")],
    to: Annotated[ApiDate, Query()],
) -> list[PlanDay]:
    return await service.list_days(household, from_, to)


@router.get("/days/{date}/candidates", operation_id="listDayCandidates", response_model=list[SlotCandidate])
async def list_day_candidates(
    day: PlanDate, household: CurrentHousehold, service: Service, protein: Annotated[str | None, Query()] = None
) -> list[SlotCandidate]:
    return await service.day_candidates(household, day, protein)


@router.put("/days/{date}/dinner", operation_id="setDayDinner", response_model=PlanDayWithUnusedBought)
async def set_day_dinner(
    day: PlanDate, body: PlanDayDinnerInput, household: CurrentHousehold, service: Service
) -> PlanDayWithUnusedBought:
    planned, unused = await service.watched(household.id, lambda: service.set_day_dinner(household, day, body))
    logger.info("setDayDinner | household=%s date=%s", household.id, day.isoformat())
    return attach(PlanDayWithUnusedBought, planned, unused)


@router.delete("/days/{date}/dinner", operation_id="clearDayDinner", response_model=UnusedBoughtAnswer)
async def clear_day_dinner(day: PlanDate, household: CurrentHousehold, service: Service) -> UnusedBoughtAnswer:
    _, unused = await service.watched(household.id, lambda: service.clear_day_dinner(household, day))
    logger.info("clearDayDinner | household=%s date=%s", household.id, day.isoformat())
    return UnusedBoughtAnswer(unusedBought=unused)
