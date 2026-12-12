"""Recipe service — the household's recipes, typed in by hand, and the rules for their lines."""

from __future__ import annotations

from decimal import Decimal
from urllib.parse import urlsplit
from uuid import UUID

from app.generated.models import ProblemCode, Recipe, RecipeInput
from app.repositories.protocols import (
    FreezerMealRepositoryProtocol,
    IngredientRepositoryProtocol,
    InUseError,
    RecipeFields,
    RecipeLineFields,
    RecipeRepositoryProtocol,
    StoredRecipe,
    UnknownIngredientError,
)
from app.services.errors import conflict, not_found, save_named, unprocessable
from app.services.household import Household

NOT_FOUND = "Recipe not found."
IN_USE = "Recipe is still used by something in the household."
UNKNOWN_INGREDIENT = "lines[{index}].ingredientId is not one of the household's ingredients."
UNKNOWN_INGREDIENT_SINCE = "A line's ingredient is no longer one of the household's ingredients."


def _model(stored: StoredRecipe) -> Recipe:
    return Recipe.model_validate(
        {
            "id": stored.id,
            "name": stored.name,
            "servings": stored.servings,
            "cookingMinutes": stored.cooking_minutes,
            "lines": [{"ingredientId": line.ingredient_id, "amount": float(line.amount)} for line in stored.lines],
            "instructions": stored.instructions,
            "sourceUrl": stored.source_url,
        }
    )


def _duplicate(name: str) -> str:
    return f"A recipe named {name} already exists."


def _blank_to_none(text: str | None) -> str | None:
    """The router has trimmed the text already. Blank text is stored as null."""
    return text or None


def check_source_url(url: str | None) -> None:
    """A source link is a full http or https link. 422 otherwise."""
    if url is None:
        return
    parts = urlsplit(url)
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc or any(c.isspace() for c in url):
        raise unprocessable("sourceUrl must be a full http:// or https:// link.")


def check_lines(body: RecipeInput) -> None:
    """Each ingredient appears at most once in a recipe. 422 otherwise."""
    seen: set[UUID] = set()
    for index, line in enumerate(body.lines):
        if line.ingredient_id in seen:
            raise unprocessable(
                f"lines[{index}].ingredientId is already in the recipe. Each ingredient is listed once."
            )
        seen.add(line.ingredient_id)


class RecipeService:
    def __init__(
        self,
        recipe_repo: RecipeRepositoryProtocol,
        ingredient_repo: IngredientRepositoryProtocol,
        freezer_meal_repo: FreezerMealRepositoryProtocol,
    ) -> None:
        self._recipes = recipe_repo
        self._ingredients = ingredient_repo
        self._freezer_meals = freezer_meal_repo

    async def list(self, household: Household) -> list[Recipe]:
        return [_model(stored) for stored in await self._recipes.list_for_household(household.id)]

    async def get(self, household: Household, recipe_id: UUID) -> Recipe:
        stored = await self._recipes.get(household.id, recipe_id)
        if stored is None:
            raise not_found(NOT_FOUND)
        return _model(stored)

    async def create(self, household: Household, body: RecipeInput) -> Recipe:
        fields = await self._fields(household, body)
        try:
            stored = await save_named(self._recipes.create(household.id, fields), duplicate=_duplicate(fields.name))
        except UnknownIngredientError:
            raise unprocessable(UNKNOWN_INGREDIENT_SINCE) from None
        return _model(stored)

    async def update(self, household: Household, recipe_id: UUID, body: RecipeInput) -> Recipe:
        fields = await self._fields(household, body)
        try:
            stored = await save_named(
                self._recipes.update(household.id, recipe_id, fields),
                duplicate=_duplicate(fields.name),
                missing=NOT_FOUND,
            )
        except UnknownIngredientError:
            raise unprocessable(UNKNOWN_INGREDIENT_SINCE) from None
        return _model(stored)

    async def delete(self, household: Household, recipe_id: UUID) -> None:
        # The foreign keys decide whether something uses it (see RecipeRepository.delete), so a ready-made meal saved
        # at the same moment is still a 409. The count only words the answer. Planned dinners never block a delete.
        try:
            deleted = await self._recipes.delete(household.id, recipe_id)
        except InUseError:
            raise conflict(await self._in_use(household, recipe_id), code=ProblemCode.IN_USE) from None
        if not deleted:
            raise not_found(NOT_FOUND)

    async def _in_use(self, household: Household, recipe_id: UUID) -> str:
        """The 409 detail for a delete."""
        if meals := await self._freezer_meals.count_for_recipe(household.id, recipe_id):
            return f"Recipe is still used by ready-made meals in the freezer: {meals}."
        return IN_USE

    async def _fields(self, household: Household, body: RecipeInput) -> RecipeFields:
        check_lines(body)
        source_url = _blank_to_none(body.source_url)
        check_source_url(source_url)
        # Each line's ingredient is locked FOR SHARE until the request ends, so its base unit can't change (and it
        # can't be deleted) between this check and the save: IngredientService waits for the lock before it counts
        # the recipes that use it.
        for index, line in enumerate(body.lines):
            if await self._ingredients.get_locked(household.id, line.ingredient_id, for_change=False) is None:
                raise unprocessable(UNKNOWN_INGREDIENT.format(index=index))
        return RecipeFields(
            name=body.name,
            servings=body.servings,
            cooking_minutes=body.cooking_minutes,
            # From the float's shortest form, so 0.1 is stored as 0.1 and not as its binary approximation.
            lines=tuple(
                RecipeLineFields(ingredient_id=line.ingredient_id, amount=Decimal(repr(line.amount)))
                for line in body.lines
            ),
            instructions=_blank_to_none(body.instructions),
            source_url=source_url,
        )
