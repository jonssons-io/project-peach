"""Plan service — starting a plan (the planner's draft), confirming it and discarding it."""

from __future__ import annotations

from datetime import date, timedelta
from random import Random
from uuid import UUID

from app.generated.models import CurrentPlans, Plan, PlanInput, ProblemCode
from app.repositories.protocols import (
    PlanRepositoryProtocol,
    RecipeRepositoryProtocol,
    SettingsRepositoryProtocol,
    StoredPlan,
)
from app.services.calendar_trigger import CalendarSyncTriggerProtocol, NoCalendarSync
from app.services.errors import conflict, not_found, unprocessable
from app.services.household import Household
from app.services.planner import Candidate, days_of, propose
from app.services.settings import DEFAULT_SETTINGS

MAX_PLAN_DAYS = 42
DRAFT = "draft"
ACTIVE = "active"

NOT_FOUND = "Plan not found."
ACTIVE_PLAN = "The household already has an active plan, until {last_day}."


def to_model(plan: StoredPlan) -> Plan:
    return Plan.model_validate(
        {
            "id": plan.id,
            "firstDay": plan.first_day,
            "lastDay": plan.last_day,
            "status": plan.status,
            "days": [
                {
                    "date": day.day,
                    "dinner": None
                    if day.dinner is None
                    else {
                        "recipeId": day.dinner.recipe_id,
                        "recipeName": day.dinner.recipe_name,
                        "servings": day.dinner.servings,
                    },
                }
                for day in plan.days
            ],
        }
    )


class PlanService:
    def __init__(
        self,
        plan_repo: PlanRepositoryProtocol,
        recipe_repo: RecipeRepositoryProtocol,
        settings_repo: SettingsRepositoryProtocol,
        random: Random | None = None,
        *,
        calendar_sync: CalendarSyncTriggerProtocol | None = None,
    ) -> None:
        self._plans = plan_repo
        self._recipes = recipe_repo
        self._settings = settings_repo
        self._random = random or Random()
        # Every change to the active plan's days wakes the calendar sync (#82), which writes their entries.
        self._calendar_sync = calendar_sync or NoCalendarSync()

    async def current(self, household: Household) -> CurrentPlans:
        today = await self._plans.today()
        active = await self._plans.find_current(household.id, ACTIVE, today)
        draft = await self._plans.find_current(household.id, DRAFT, today)
        return CurrentPlans(
            active=None if active is None else to_model(active),
            draft=None if draft is None else to_model(draft),
        )

    async def create(self, household: Household, body: PlanInput) -> Plan:
        """A draft with the planner's proposal for the period, replacing the household's draft."""
        today = await self._plans.today()
        if body.first_day < today:
            raise unprocessable(f"firstDay is before today ({today.isoformat()}).")
        if body.last_day < body.first_day:
            raise unprocessable("lastDay is before firstDay.")
        if (body.last_day - body.first_day).days + 1 > MAX_PLAN_DAYS:
            raise unprocessable(f"A plan has at most {MAX_PLAN_DAYS} days.")

        await self._plans.lock_plans(household.id)
        await self._refuse_while_active(household, today)
        settings = await self._settings.get(household.id) or DEFAULT_SETTINGS
        candidates = [
            Candidate(id=recipe.id, name=recipe.name) for recipe in await self._recipes.list_for_planning(household.id)
        ]
        last_planned = await self._plans.last_planned(
            household.id, since=body.first_day - timedelta(days=settings.recipe_gap_days), before=body.first_day
        )
        days = propose(
            days_of(body.first_day, body.last_day),
            candidates,
            last_planned=last_planned,
            recipe_gap_days=settings.recipe_gap_days,
            servings=settings.default_servings,
            random=self._random,
        )
        return to_model(await self._plans.replace_draft(household.id, body.first_day, body.last_day, days))

    async def confirm(self, household: Household, plan_id: UUID) -> Plan:
        """Make the draft the household's active plan."""
        today = await self._plans.today()
        await self._plans.lock_plans(household.id)
        plan = await self._plans.get(household.id, plan_id)
        if plan is None:
            raise not_found(NOT_FOUND)
        if plan.status != DRAFT:
            raise conflict(
                "Only a draft can be confirmed, and this plan is already active.", code=ProblemCode.PLAN_NOT_DRAFT
            )
        if plan.last_day < today:
            raise unprocessable(f"The draft's last day ({plan.last_day.isoformat()}) has passed.")
        await self._refuse_while_active(household, today)
        plan = await self._plans.activate(household.id, plan_id)
        self._calendar_sync.wake(household.id)
        return to_model(plan)

    async def delete(self, household: Household, plan_id: UUID) -> None:
        """Discard a draft. The active plan can't be discarded."""
        await self._plans.lock_plans(household.id)
        plan = await self._plans.get(household.id, plan_id)
        if plan is None:
            raise not_found(NOT_FOUND)
        if plan.status != DRAFT:
            raise conflict("Only a draft can be discarded, and this plan is active.", code=ProblemCode.PLAN_NOT_DRAFT)
        await self._plans.delete(household.id, plan_id)
        self._calendar_sync.wake(household.id)

    async def _refuse_while_active(self, household: Household, today: date) -> None:
        # TODO(#84): a new plan merges into the active one instead.
        active = await self._plans.find_current(household.id, ACTIVE, today)
        if active is not None:
            raise conflict(ACTIVE_PLAN.format(last_day=active.last_day.isoformat()), code=ProblemCode.PLAN_ACTIVE)
