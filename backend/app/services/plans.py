"""Plan service — starting a plan (the planner's draft), confirming it and discarding it, and proposing days again
when their events change."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Sequence
from datetime import date, timedelta
from random import Random
from uuid import UUID

from app.generated.models import CurrentPlans, Plan, PlanInput, ProblemCode
from app.repositories.protocols import (
    EventRepositoryProtocol,
    PlanRepositoryProtocol,
    RecipeRepositoryProtocol,
    SettingsRepositoryProtocol,
    StoredEvent,
    StoredPlan,
)
from app.services.errors import conflict, not_found, unprocessable
from app.services.household import Household
from app.services.planner import Candidate, day_rules, days_of, propose
from app.services.settings import DEFAULT_SETTINGS

MAX_PLAN_DAYS = 42
DRAFT = "draft"
ACTIVE = "active"

NOT_FOUND = "Plan not found."
ACTIVE_PLAN = "The household already has an active plan, until {last_day}."


def to_model(plan: StoredPlan, events: Sequence[StoredEvent]) -> Plan:
    """The plan as the API shows it. The day's events decide what each day is, as the plan is read (see `PlanDinner`):
    a no-dinner day has none, a leftovers day eats what its cooking day in this plan cooks, and a freezer day eats the
    meals its event still reserves. A cooking day is cooked bigger by the servings of every leftovers day eating from
    it."""
    by_day: dict[date, list[StoredEvent]] = defaultdict(list)
    for event in events:
        by_day[event.day].append(event)
    stored = {day.day: day for day in plan.days}

    dinners: dict[date, dict | None] = {}
    for day in plan.days:
        kinds = {event.kind: event for event in by_day[day.day]}
        leftovers = kinds.get("needLeftovers")
        if "noDinner" in kinds:
            dinners[day.day] = None
        elif leftovers is not None and leftovers.source_day is None:
            dinners[day.day] = _freezer_dinner(leftovers)
        elif leftovers is not None:
            cooking_day = stored.get(leftovers.source_day)
            cooked = None if cooking_day is None else cooking_day.dinner
            dinners[day.day] = (
                None
                if cooked is None or day.leftovers_servings is None
                else _dinner(cooked.recipe_id, cooked.recipe_name, day.leftovers_servings, leftovers_of=cooking_day.day)
            )
        elif day.dinner is not None:
            dinners[day.day] = _dinner(day.dinner.recipe_id, day.dinner.recipe_name, day.dinner.servings)
        else:
            dinners[day.day] = None
    for dinner in list(dinners.values()):
        if dinner is not None and dinner["leftoversOf"] is not None:
            dinners[dinner["leftoversOf"]]["servings"] += dinner["servings"]

    return Plan.model_validate(
        {
            "id": plan.id,
            "firstDay": plan.first_day,
            "lastDay": plan.last_day,
            "status": plan.status,
            "days": [{"date": day.day, "dinner": dinners[day.day]} for day in plan.days],
        }
    )


def _dinner(recipe_id: UUID | None, recipe_name: str, servings: int, *, leftovers_of: date | None = None) -> dict:
    return {
        "recipeId": recipe_id,
        "recipeName": recipe_name,
        "servings": servings,
        "leftoversOf": leftovers_of,
        "fromFreezer": [],
    }


def _freezer_dinner(event: StoredEvent) -> dict | None:
    """A freezer day's dinner: the meals still in the freezer, or None when they are all gone."""
    if not event.meals:
        return None
    first = event.meals[0]
    return {
        **_dinner(first.recipe_id, first.recipe_name, sum(meal.servings for meal in event.meals)),
        "fromFreezer": [
            {"mealId": meal.id, "recipeId": meal.recipe_id, "recipeName": meal.recipe_name, "servings": meal.servings}
            for meal in event.meals
        ],
    }


class PlanService:
    def __init__(
        self,
        plan_repo: PlanRepositoryProtocol,
        recipe_repo: RecipeRepositoryProtocol,
        settings_repo: SettingsRepositoryProtocol,
        event_repo: EventRepositoryProtocol,
        random: Random | None = None,
    ) -> None:
        self._plans = plan_repo
        self._recipes = recipe_repo
        self._settings = settings_repo
        self._events = event_repo
        self._random = random or Random()

    async def current(self, household: Household) -> CurrentPlans:
        today = await self._plans.today()
        active = await self._plans.find_current(household.id, ACTIVE, today)
        draft = await self._plans.find_current(household.id, DRAFT, today)
        return CurrentPlans(
            active=None if active is None else await self._model(household.id, active),
            draft=None if draft is None else await self._model(household.id, draft),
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
        candidates = await self._candidates(household.id)
        events = await self._events.list_between(household.id, body.first_day, body.last_day)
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
            rules=day_rules(events),
        )
        plan = await self._plans.replace_draft(household.id, body.first_day, body.last_day, days)
        return to_model(plan, events)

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
        return await self._model(household.id, await self._plans.activate(household.id, plan_id))

    async def delete(self, household: Household, plan_id: UUID) -> None:
        """Discard a draft. The active plan can't be discarded."""
        await self._plans.lock_plans(household.id)
        plan = await self._plans.get(household.id, plan_id)
        if plan is None:
            raise not_found(NOT_FOUND)
        if plan.status != DRAFT:
            raise conflict("Only a draft can be discarded, and this plan is active.", code=ProblemCode.PLAN_NOT_DRAFT)
        await self._plans.delete(household.id, plan_id)

    async def _refuse_while_active(self, household: Household, today: date) -> None:
        # TODO(#84): a new plan merges into the active one instead.
        active = await self._plans.find_current(household.id, ACTIVE, today)
        if active is not None:
            raise conflict(ACTIVE_PLAN.format(last_day=active.last_day.isoformat()), code=ProblemCode.PLAN_ACTIVE)

    async def repropose(self, household_id: str, dates: Collection[date]) -> None:
        """Propose these days again in the household's draft and active plan, where they are in the plan from today
        on, after their events changed. Every other day keeps its dinner. The caller holds `lock_plans`."""
        today = await self._plans.today()
        targets: list[tuple[StoredPlan, list[date]]] = []
        for status in (DRAFT, ACTIVE):
            plan = await self._plans.find_current(household_id, status, today)
            if plan is None:
                continue
            touched = sorted({day for day in dates if day >= today and plan.first_day <= day <= plan.last_day})
            if touched:
                targets.append((plan, touched))
        if not targets:
            return
        settings = await self._settings.get(household_id) or DEFAULT_SETTINGS
        # Locked FOR KEY SHARE before any day is written, as `create` does, so a recipe delete can't deadlock with it.
        candidates = await self._candidates(household_id)
        for plan, touched in targets:
            events = await self._events.list_between(household_id, plan.first_day, plan.last_day)
            last_planned = await self._plans.last_planned(
                household_id, since=plan.first_day - timedelta(days=settings.recipe_gap_days), before=plan.first_day
            )
            days = propose(
                touched,
                candidates,
                last_planned=last_planned,
                recipe_gap_days=settings.recipe_gap_days,
                servings=settings.default_servings,
                random=self._random,
                rules=day_rules(events),
                kept=[day for day in plan.days if day.day not in touched],
            )
            await self._plans.save_days(household_id, plan.id, days)

    async def _model(self, household_id: str, plan: StoredPlan) -> Plan:
        return to_model(plan, await self._events.list_between(household_id, plan.first_day, plan.last_day))

    async def _candidates(self, household_id: str) -> list[Candidate]:
        return [
            Candidate(
                id=recipe.id,
                name=recipe.name,
                cooking_minutes=recipe.cooking_minutes,
                special_tags=recipe.special_tags,
            )
            for recipe in await self._recipes.list_for_planning(household_id)
        ]
