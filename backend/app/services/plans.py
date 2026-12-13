"""Plan service — starting a plan (the planner's draft), confirming it, discarding it, and changing a day's side."""

from __future__ import annotations

from datetime import date, timedelta
from random import Random
from uuid import UUID

from app.generated.models import (
    CurrentPlans,
    IngredientSide,
    Plan,
    PlanDaySideInput,
    PlanInput,
    ProblemCode,
    RecipeSide,
)
from app.repositories.protocols import (
    IngredientRepositoryProtocol,
    IngredientSideFields,
    PlanRepositoryProtocol,
    PreferredSideFields,
    RecipeRepositoryProtocol,
    RecipeSideFields,
    SettingsRepositoryProtocol,
    StoredPlan,
)
from app.services.errors import conflict, not_found, unprocessable
from app.services.household import Household
from app.services.planner import Candidate, days_of, pick_sides, propose
from app.services.settings import DEFAULT_SETTINGS

MAX_PLAN_DAYS = 42
DRAFT = "draft"
ACTIVE = "active"

NOT_FOUND = "Plan not found."
DAY_NOT_FOUND = "The plan has no day {day}: it runs from {first_day} to {last_day}."
PAST_DAY = "{day} is before today ({today}). Days before today can't change."
NO_DINNER = "{day} has no dinner, so it has no side."
NOT_A_SIDE = "side is not one of the preferred sides of {recipe}."
ACTIVE_PLAN = "The household already has an active plan, until {last_day}."


def _side_json(side: PreferredSideFields | None) -> dict | None:
    match side:
        case IngredientSideFields(ingredient_id=ingredient_id):
            return {"kind": "ingredient", "ingredientId": ingredient_id}
        case RecipeSideFields(recipe_id=recipe_id):
            return {"kind": "recipe", "recipeId": recipe_id}
        case None:
            return None


def _side_fields(side: IngredientSide | RecipeSide | None) -> PreferredSideFields | None:
    match side:
        case IngredientSide():
            return IngredientSideFields(ingredient_id=side.ingredient_id)
        case RecipeSide():
            return RecipeSideFields(recipe_id=side.recipe_id)
        case None:
            return None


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
                        "side": _side_json(day.dinner.side),
                    },
                    # TODO(#62): the planner's No suitable option flag, with its reasons.
                    "noSuitableOption": None,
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
        ingredient_repo: IngredientRepositoryProtocol,
        random: Random | None = None,
    ) -> None:
        self._plans = plan_repo
        self._recipes = recipe_repo
        self._settings = settings_repo
        self._ingredients = ingredient_repo
        self._random = random or Random()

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
            Candidate(
                id=recipe.id,
                name=recipe.name,
                ingredient_ids=frozenset(line.ingredient_id for line in recipe.lines),
                sides=recipe.sides,
            )
            for recipe in await self._recipes.list_for_planning(household.id)
        ]
        side_recipes = {
            recipe.id: frozenset(line.ingredient_id for line in recipe.lines)
            for recipe in await self._recipes.list_sides_for_planning(household.id)
        }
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
        days = pick_sides(days, candidates, side_recipes=side_recipes, random=self._random)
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
        return to_model(await self._plans.activate(household.id, plan_id))

    async def delete(self, household: Household, plan_id: UUID) -> None:
        """Discard a draft. The active plan can't be discarded."""
        await self._plans.lock_plans(household.id)
        plan = await self._plans.get(household.id, plan_id)
        if plan is None:
            raise not_found(NOT_FOUND)
        if plan.status != DRAFT:
            raise conflict("Only a draft can be discarded, and this plan is active.", code=ProblemCode.PLAN_NOT_DRAFT)
        await self._plans.delete(household.id, plan_id)

    async def set_side(self, household: Household, plan_id: UUID, day: date, body: PlanDaySideInput) -> Plan:
        """Change a day's side to another of its recipe's preferred sides, or remove it (None).

        On the draft and the active plan, on a day from today on with a dinner. Locks, in this order: the household's
        plans, the dinner's recipe FOR SHARE (so its sides can't change and it can't be deleted), then the side's
        ingredient or side recipe FOR SHARE (so it can't be deleted or made a main), before the plan day is written.
        Referenced rows before the referencing one, as a delete's foreign key check takes them.
        """
        today = await self._plans.today()
        await self._plans.lock_plans(household.id)
        plan = await self._plans.get(household.id, plan_id)
        if plan is None:
            raise not_found(NOT_FOUND)
        planned = next((planned for planned in plan.days if planned.day == day), None)
        if planned is None:
            raise not_found(
                DAY_NOT_FOUND.format(
                    day=day.isoformat(), first_day=plan.first_day.isoformat(), last_day=plan.last_day.isoformat()
                )
            )
        if day < today:
            raise unprocessable(PAST_DAY.format(day=day.isoformat(), today=today.isoformat()))
        dinner = planned.dinner
        if dinner is None or dinner.recipe_id is None:
            raise unprocessable(NO_DINNER.format(day=day.isoformat()))
        # A recipe deleted since the plan was read has emptied the day (RecipeService.delete), and the recipe can't be
        # deleted once it is locked here.
        if await self._recipes.get_locked(household.id, dinner.recipe_id, for_change=False) is None:
            raise unprocessable(NO_DINNER.format(day=day.isoformat()))
        side = _side_fields(body.side)
        if side is not None:
            await self._lock_side(household, side, dinner.recipe_name)
            recipe = await self._recipes.get(household.id, dinner.recipe_id)
            if recipe is None or side not in recipe.sides:
                raise unprocessable(NOT_A_SIDE.format(recipe=dinner.recipe_name))
        if side != dinner.side:
            await self._plans.set_side(household.id, plan_id, day, side)
        stored = await self._plans.get(household.id, plan_id)
        if stored is None:
            raise AssertionError("The plan is gone, although the household's plans were locked.")
        return to_model(stored)

    async def _lock_side(self, household: Household, side: PreferredSideFields, recipe_name: str) -> None:
        """Lock the side's ingredient or side recipe FOR SHARE. 422 when the household has none with that id."""
        match side:
            case IngredientSideFields(ingredient_id=ingredient_id):
                locked = await self._ingredients.get_locked(household.id, ingredient_id, for_change=False)
            case RecipeSideFields(recipe_id=recipe_id):
                locked = await self._recipes.get_locked(household.id, recipe_id, for_change=False)
        if locked is None:
            raise unprocessable(NOT_A_SIDE.format(recipe=recipe_name))

    async def _refuse_while_active(self, household: Household, today: date) -> None:
        # TODO(#84): a new plan merges into the active one instead.
        active = await self._plans.find_current(household.id, ACTIVE, today)
        if active is not None:
            raise conflict(ACTIVE_PLAN.format(last_day=active.last_day.isoformat()), code=ProblemCode.PLAN_ACTIVE)
