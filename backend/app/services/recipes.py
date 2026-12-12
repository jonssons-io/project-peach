"""Recipe service — the household's recipes, typed in by hand, and the rules for their lines."""

from __future__ import annotations

from decimal import Decimal
from urllib.parse import urlsplit
from uuid import UUID

from app.generated.models import IngredientSide, Recipe, RecipeInput, RecipeSide
from app.repositories.protocols import (
    IngredientRepositoryProtocol,
    IngredientSideFields,
    PreferredSideFields,
    RecipeFields,
    RecipeLineFields,
    RecipeRepositoryProtocol,
    RecipeSideFields,
    StoredRecipe,
    UnknownIngredientError,
    UnknownSideError,
)
from app.services.errors import not_found, save_named, unprocessable
from app.services.household import Household

NOT_FOUND = "Recipe not found."
UNKNOWN_INGREDIENT = "lines[{index}].ingredientId is not one of the household's ingredients."
UNKNOWN_INGREDIENT_SINCE = "A line's ingredient is no longer one of the household's ingredients."
UNKNOWN_SIDE_INGREDIENT = "sides[{index}].ingredientId is not one of the household's ingredients."
UNKNOWN_SIDE_RECIPE = "sides[{index}].recipeId is not one of the household's recipes."
SIDE_IS_A_MAIN = "sides[{index}].recipeId is a main, not a side. Only a recipe with isSide true can be a side."
SIDE_IS_ITSELF = "sides[{index}].recipeId is the recipe itself. A recipe can't be its own side."
UNKNOWN_SIDE_SINCE = "A side is no longer one of the household's ingredients or side recipes."


def _side_json(side: PreferredSideFields) -> dict:
    match side:
        case IngredientSideFields(ingredient_id=ingredient_id):
            return {"kind": "ingredient", "ingredientId": ingredient_id}
        case RecipeSideFields(recipe_id=recipe_id):
            return {"kind": "recipe", "recipeId": recipe_id}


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
            "isSide": stored.is_side,
            "sides": [_side_json(side) for side in stored.sides],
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


def _side_fields(side: IngredientSide | RecipeSide) -> PreferredSideFields:
    match side:
        case IngredientSide():
            return IngredientSideFields(ingredient_id=side.ingredient_id)
        case RecipeSide():
            return RecipeSideFields(recipe_id=side.recipe_id)


def check_sides(body: RecipeInput, recipe_id: UUID | None) -> None:
    """A side has no sides, each side is listed once, and a recipe isn't its own side. 422 otherwise."""
    if body.is_side and body.sides:
        raise unprocessable("sides must be empty when isSide is true. A side has no sides of its own.")
    seen: set[PreferredSideFields] = set()
    for index, side in enumerate(body.sides):
        fields = _side_fields(side)
        if fields in seen:
            raise unprocessable(f"sides[{index}] is already in the recipe's sides. Each side is listed once.")
        seen.add(fields)
        if recipe_id is not None and fields == RecipeSideFields(recipe_id=recipe_id):
            raise unprocessable(SIDE_IS_ITSELF.format(index=index))


def check_body(body: RecipeInput, recipe_id: UUID | None) -> None:
    """The rules that need only the body (and the recipe's own id on update). 422 otherwise."""
    check_lines(body)
    check_source_url(_blank_to_none(body.source_url))
    check_sides(body, recipe_id)


class RecipeService:
    def __init__(self, recipe_repo: RecipeRepositoryProtocol, ingredient_repo: IngredientRepositoryProtocol) -> None:
        self._recipes = recipe_repo
        self._ingredients = ingredient_repo

    async def list(self, household: Household) -> list[Recipe]:
        return [_model(stored) for stored in await self._recipes.list_for_household(household.id)]

    async def get(self, household: Household, recipe_id: UUID) -> Recipe:
        stored = await self._recipes.get(household.id, recipe_id)
        if stored is None:
            raise not_found(NOT_FOUND)
        return _model(stored)

    async def create(self, household: Household, body: RecipeInput) -> Recipe:
        check_body(body, None)
        fields = await self._fields(household, body)
        try:
            stored = await save_named(self._recipes.create(household.id, fields), duplicate=_duplicate(fields.name))
        except UnknownIngredientError:
            raise unprocessable(UNKNOWN_INGREDIENT_SINCE) from None
        except UnknownSideError:
            raise unprocessable(UNKNOWN_SIDE_SINCE) from None
        return _model(stored)

    async def update(self, household: Household, recipe_id: UUID, body: RecipeInput) -> Recipe:
        check_body(body, recipe_id)
        # Locked FOR UPDATE before anything else, so a main saved at the same moment that adds this recipe as a side
        # waits, and then sees whether it is still a side.
        if await self._recipes.get_locked(household.id, recipe_id, for_change=True) is None:
            raise not_found(NOT_FOUND)
        fields = await self._fields(household, body)
        try:
            stored = await save_named(
                self._recipes.update(household.id, recipe_id, fields),
                duplicate=_duplicate(fields.name),
                missing=NOT_FOUND,
            )
        except UnknownIngredientError:
            raise unprocessable(UNKNOWN_INGREDIENT_SINCE) from None
        except UnknownSideError:
            raise unprocessable(UNKNOWN_SIDE_SINCE) from None
        return _model(stored)

    async def delete(self, household: Household, recipe_id: UUID) -> None:
        # A side recipe is taken off every main's sides by the database (ON DELETE CASCADE), with no 409. Once the
        # freezer stash refers to recipes (#56), a recipe it still uses is 409.
        if not await self._recipes.delete(household.id, recipe_id):
            raise not_found(NOT_FOUND)

    async def _fields(self, household: Household, body: RecipeInput) -> RecipeFields:
        # Each line's ingredient is locked FOR SHARE until the request ends, so its base unit can't change (and it
        # can't be deleted) between this check and the save: IngredientService waits for the lock before it counts
        # the recipes that use it.
        for index, line in enumerate(body.lines):
            if await self._ingredients.get_locked(household.id, line.ingredient_id, for_change=False) is None:
                raise unprocessable(UNKNOWN_INGREDIENT.format(index=index))
        sides = tuple(_side_fields(side) for side in body.sides)
        await self._lock_sides(household, sides)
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
            source_url=_blank_to_none(body.source_url),
            is_side=body.is_side,
            sides=sides,
        )

    async def _lock_sides(self, household: Household, sides: tuple[PreferredSideFields, ...]) -> None:
        """422 unless every side is one of the household's ingredients or side recipes.

        Each is locked FOR SHARE until the request ends: an ingredient so it can't be deleted, and a side recipe so it
        can't become a main before this recipe is saved. The foreign keys hold both rules too, as a last resort.
        """
        for index, side in enumerate(sides):
            match side:
                case IngredientSideFields(ingredient_id=ingredient_id):
                    if await self._ingredients.get_locked(household.id, ingredient_id, for_change=False) is None:
                        raise unprocessable(UNKNOWN_SIDE_INGREDIENT.format(index=index))
                case RecipeSideFields(recipe_id=side_recipe_id):
                    locked = await self._recipes.get_locked(household.id, side_recipe_id, for_change=False)
                    if locked is None:
                        raise unprocessable(UNKNOWN_SIDE_RECIPE.format(index=index))
                    if not locked.is_side:
                        raise unprocessable(SIDE_IS_A_MAIN.format(index=index))
