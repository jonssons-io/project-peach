"""Ready-made meal service — the cooked recipes in the household's freezer, and which recipes may be added."""

from __future__ import annotations

from datetime import date
from itertools import groupby
from uuid import UUID

from app.generated.models import FreezerMeal, FreezerMealGroup, FreezerMealInput, ProblemCode
from app.repositories.protocols import (
    EventRepositoryProtocol,
    FreezerMealFields,
    FreezerMealRepositoryProtocol,
    LockedRecipe,
    RecipeRepositoryProtocol,
    StoredFreezerMeal,
)
from app.services.errors import conflict, not_found, unprocessable
from app.services.household import Household

NOT_FOUND = "Ready-made meal not found."
UNKNOWN_RECIPE = "recipeId is not one of the household's recipes."


def _model(stored: StoredFreezerMeal, planned_for: date | None) -> FreezerMeal:
    return FreezerMeal.model_validate(
        {
            "id": stored.id,
            "recipeId": stored.recipe_id,
            "servings": stored.servings,
            "addedOn": stored.added_on,
            "plannedFor": planned_for,
            "plannedFrom": stored.planned_from,
        }
    )


class FreezerMealService:
    def __init__(
        self,
        freezer_meal_repo: FreezerMealRepositoryProtocol,
        recipe_repo: RecipeRepositoryProtocol,
        event_repo: EventRepositoryProtocol,
    ) -> None:
        self._meals = freezer_meal_repo
        self._recipes = recipe_repo
        self._events = event_repo

    async def list(self, household: Household) -> list[FreezerMealGroup]:
        """One group per recipe, in the order the repository gives: recipe name A–Ö, then oldest first."""
        stored = await self._meals.list_for_household(household.id)
        reserved = await self._events.reserved(household.id)
        return [
            FreezerMealGroup(
                recipeId=recipe_id,
                meals=[_model(meal, reserved[meal.id].day if meal.id in reserved else None) for meal in meals],
            )
            for recipe_id, meals in groupby(stored, key=lambda meal: meal.recipe_id)
        ]

    async def create(self, household: Household, body: FreezerMealInput) -> FreezerMeal:
        _check_recipe(
            await self._recipes.get_locked(household.id, body.recipe_id, for_change=False), keeps_recipe=False
        )
        # A new meal is never reserved.
        return _model(await self._meals.create(household.id, _fields(body)), None)

    async def update(self, household: Household, meal_id: UUID, body: FreezerMealInput) -> FreezerMeal:
        # The recipe is locked before the meal, because a recipe delete locks the recipe before its foreign key check
        # reads the meals: the other order could deadlock with it.
        recipe = await self._recipes.get_locked(household.id, body.recipe_id, for_change=False)
        current = await self._meals.get_locked(household.id, meal_id)
        if current is None:
            raise not_found(NOT_FOUND)
        _refuse_planned(current)
        _check_recipe(recipe, keeps_recipe=body.recipe_id == current.recipe_id)
        stored = await self._meals.update(household.id, meal_id, _fields(body))
        if stored is None:
            raise not_found(NOT_FOUND)
        # A reserved meal stays reserved. The day that reserved it eats it as it is now, as the plan is read.
        reserved = await self._events.reserved(household.id, [meal_id])
        return _model(stored, reserved[meal_id].day if meal_id in reserved else None)

    async def delete(self, household: Household, meal_id: UUID) -> None:
        # A reserved meal is taken off its event (ON DELETE CASCADE). The day that reserved it eats what is left of its
        # meals, as the plan is read, so no plan day is written here.
        current = await self._meals.get_locked(household.id, meal_id)
        if current is None:
            raise not_found(NOT_FOUND)
        _refuse_planned(current)
        if not await self._meals.delete(household.id, meal_id):
            raise not_found(NOT_FOUND)


def _refuse_planned(meal: StoredFreezerMeal) -> None:
    """409: a planned box follows the dinner that makes it, so it can't be changed or removed here."""
    if meal.planned_from is not None:
        raise conflict(
            f"This box is planned: {meal.planned_from.isoformat()}'s dinner makes it, so it follows that dinner.",
            code=ProblemCode.PLANNED_MEAL,
        )


def _check_recipe(recipe: LockedRecipe | None, *, keeps_recipe: bool) -> None:
    """422 unless the recipe is the household's and may get a meal: only recipes tagged freezable do.

    The caller has locked the recipe FOR SHARE until the request's transaction ends, so it can't be deleted or lose the
    tag between this check and the save. A meal that keeps its recipe stays allowed after the recipe loses the tag.
    """
    if recipe is None:
        raise unprocessable(UNKNOWN_RECIPE)
    if not keeps_recipe and not recipe.freezable:
        raise unprocessable(f"{recipe.name} isn't tagged freezable: freezable is false.")


def _fields(body: FreezerMealInput) -> FreezerMealFields:
    return FreezerMealFields(recipe_id=body.recipe_id, servings=body.servings)
