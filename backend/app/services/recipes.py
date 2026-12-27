"""Recipe service — the household's recipes, typed in by hand, and the rules for their lines, tags, main protein and
sides."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from urllib.parse import urlsplit
from uuid import UUID

from app.generated.models import IngredientSideInput, ProblemCode, Recipe, RecipeInput, RecipeSideInput
from app.repositories.protocols import (
    DuplicateTagError,
    FreezerMealRepositoryProtocol,
    IngredientRepositoryProtocol,
    IngredientSideFields,
    InUseError,
    MainSide,
    PlanRepositoryProtocol,
    PreferredSideFields,
    RecipeFields,
    RecipeLineFields,
    RecipeRepositoryProtocol,
    RecipeSideFields,
    StoredRecipe,
    UnknownIngredientError,
    UnknownSideError,
)
from app.services.calendar_trigger import CalendarSyncTriggerProtocol, NoCalendarSync
from app.services.errors import conflict, not_found, save_named, unprocessable
from app.services.household import Household
from app.services.protein_families import is_single_emoji
from app.services.unused import Unused, find_unused

NOT_FOUND = "Recipe not found."
IN_USE = "Recipe is still used by something in the household."
UNKNOWN_INGREDIENT = "lines[{index}].ingredientId is not one of the household's ingredients."
UNKNOWN_INGREDIENT_SINCE = "A line's ingredient is no longer one of the household's ingredients."
DUPLICATE_TAG = "specialTags has the same tag twice. Each tag is listed once, and case is ignored."
MAIN_PROTEIN_NOT_NULL = "mainProteinIngredientId must be null: none of the recipe's ingredients is a protein."
MAIN_PROTEIN_NOT_A_PROTEIN = "mainProteinIngredientId must be one of the recipe's ingredients that is a protein."
MAIN_PROTEIN_REQUIRED = "mainProteinIngredientId is required: several of the recipe's ingredients are proteins."
UNKNOWN_SIDE_INGREDIENT = "sides[{index}].ingredientId is not one of the household's ingredients."
UNKNOWN_SIDE_RECIPE = "sides[{index}].recipeId is not one of the household's recipes."
SIDE_IS_A_MAIN = "sides[{index}].recipeId is a main, not a side. Only a recipe with isSide true can be a side."
SIDE_IS_ITSELF = "sides[{index}].recipeId is the recipe itself. A recipe can't be its own side."
SIDE_WITHOUT_AMOUNT = "sides[{index}].amount is required: how much of the ingredient goes with the recipe's servings."
UNKNOWN_SIDE_SINCE = "A side is no longer one of the household's ingredients or side recipes."


def main_protein(chosen: UUID | None, proteins: tuple[UUID, ...]) -> UUID | None:
    """The main protein as the API answers it, from the household's choice and the lines that are proteins now.

    The choice while it is still a protein line, otherwise the first protein line in the recipe's order, or None
    when no line is a protein. A recipe whose ingredients changed after it was saved still gets one.
    """
    if chosen in proteins:
        return chosen
    return proteins[0] if proteins else None


def _side_json(side: MainSide) -> dict:
    match side.side:
        case IngredientSideFields(ingredient_id=ingredient_id):
            amount = None if side.amount is None else float(side.amount)
            return {"kind": "ingredient", "ingredientId": ingredient_id, "always": side.always, "amount": amount}
        case RecipeSideFields(recipe_id=recipe_id):
            return {"kind": "recipe", "recipeId": recipe_id, "always": side.always, "servings": side.servings}


def _model(stored: StoredRecipe, unused: Unused) -> Recipe:
    return Recipe.model_validate(
        {
            "id": stored.id,
            "name": stored.name,
            "servings": stored.servings,
            "cookingMinutes": stored.cooking_minutes,
            "lines": [{"ingredientId": line.ingredient_id, "amount": float(line.amount)} for line in stored.lines],
            "instructions": stored.instructions,
            "sourceUrl": stored.source_url,
            "leftoverFriendly": stored.leftover_friendly,
            "freezable": stored.freezable,
            "specialTags": list(stored.special_tags),
            "mainProteinIngredientId": main_protein(stored.main_protein_ingredient_id, stored.protein_ingredient_ids),
            "emoji": stored.emoji,
            "favourite": stored.favourite,
            "isSide": stored.is_side,
            "sides": [_side_json(side) for side in stored.sides],
            "unused": unused.recipe(stored.id),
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


def check_special_tags(tags: list[str]) -> None:
    """Each tag at most once, ignoring case. 422 otherwise.

    The database's unique index compares with swedish_ci, which also catches what casefold misses.
    """
    seen: set[str] = set()
    for index, tag in enumerate(tags):
        key = tag.casefold()
        if key in seen:
            raise unprocessable(
                f"specialTags[{index}] is already in the recipe. Each tag is listed once, and case is ignored."
            )
        seen.add(key)


def check_emoji(emoji: str | None) -> None:
    """A recipe's own emoji follows a protein family's rule: exactly one emoji. 422 otherwise."""
    if emoji is not None and not is_single_emoji(emoji):
        raise unprocessable("emoji must be exactly one emoji, or null.")


def choose_main_protein(chosen: UUID | None, proteins: list[UUID]) -> UUID | None:
    """The main protein to store, from the body's choice and the lines whose ingredients are proteins. 422 if broken.

    With several proteins one must be chosen. With exactly one, null picks it. With none, it must be null.
    """
    if not proteins:
        if chosen is not None:
            raise unprocessable(MAIN_PROTEIN_NOT_NULL)
        return None
    if chosen is None:
        if len(proteins) > 1:
            raise unprocessable(MAIN_PROTEIN_REQUIRED)
        return proteins[0]
    if chosen not in proteins:
        raise unprocessable(MAIN_PROTEIN_NOT_A_PROTEIN)
    return chosen


def _side_fields(side: IngredientSideInput | RecipeSideInput) -> PreferredSideFields:
    match side:
        case IngredientSideInput():
            return IngredientSideFields(ingredient_id=side.ingredient_id)
        case RecipeSideInput():
            return RecipeSideFields(recipe_id=side.recipe_id)


def merge_sides(
    sides: Sequence[IngredientSideInput | RecipeSideInput], stored: Sequence[MainSide]
) -> tuple[MainSide, ...]:
    """The sides to store, from the body's and those the recipe already has (none for a new recipe). 422 for a plain
    ingredient without an amount.

    Two exceptions for the frontend that doesn't know the new fields yet, removed once it does (#338):
    - A side sent without `always` is in the old form. It keeps what the recipe has stored for it, whatever else is
      sent. A new one is varied, and a plain ingredient may then have no amount: today's form can't ask for it.
    - An ingredient the recipe already has without an amount may stay without one.
    """
    known = {side.side: side for side in stored}
    merged = []
    for index, sent in enumerate(sides):
        side = _side_fields(sent)
        before = known.get(side)
        if sent.always is None and before is not None:
            merged.append(before)
            continue
        always = bool(sent.always)
        if isinstance(sent, RecipeSideInput):
            merged.append(MainSide(side=side, always=always, servings=sent.servings))
            continue
        if sent.amount is None and sent.always is not None and (before is None or before.amount is not None):
            raise unprocessable(SIDE_WITHOUT_AMOUNT.format(index=index))
        # From the float's shortest form, as for a line's amount.
        amount = None if sent.amount is None else Decimal(repr(sent.amount))
        merged.append(MainSide(side=side, always=always, amount=amount))
    return tuple(merged)


def check_sides(body: RecipeInput, recipe_id: UUID | None) -> None:
    """A side has no sides, each side is listed once, and a recipe isn't its own side. 422 otherwise."""
    if body.is_side and body.sides:
        raise unprocessable("sides must be empty when isSide is true. A side has no sides of its own.")
    seen: set[PreferredSideFields] = set()
    for index, side in enumerate(body.sides):
        if side.always is None and "always" in side.model_fields_set:
            raise unprocessable(f"sides[{index}].always must be true or false.")
        fields = _side_fields(side)
        if fields in seen:
            raise unprocessable(f"sides[{index}] is already in the recipe's sides. Each side is listed once.")
        seen.add(fields)
        if recipe_id is not None and fields == RecipeSideFields(recipe_id=recipe_id):
            raise unprocessable(SIDE_IS_ITSELF.format(index=index))


def _special_tags(body: RecipeInput) -> list[str]:
    return [tag.root for tag in body.special_tags]


def _emoji(body: RecipeInput) -> str | None:
    return None if body.emoji is None else body.emoji.root


def check_body(body: RecipeInput, recipe_id: UUID | None) -> None:
    """The rules that need only the body (and the recipe's own id on update). 422 otherwise."""
    check_lines(body)
    check_source_url(_blank_to_none(body.source_url))
    check_special_tags(_special_tags(body))
    check_emoji(_emoji(body))
    check_sides(body, recipe_id)


class RecipeService:
    def __init__(
        self,
        recipe_repo: RecipeRepositoryProtocol,
        ingredient_repo: IngredientRepositoryProtocol,
        freezer_meal_repo: FreezerMealRepositoryProtocol,
        plan_repo: PlanRepositoryProtocol,
        *,
        calendar_sync: CalendarSyncTriggerProtocol | None = None,
    ) -> None:
        self._recipes = recipe_repo
        self._ingredients = ingredient_repo
        self._freezer_meals = freezer_meal_repo
        self._plans = plan_repo
        self._calendar_sync = calendar_sync or NoCalendarSync()

    async def list(self, household: Household) -> list[Recipe]:
        recipes = await self._recipes.list_for_household(household.id)
        unused = await find_unused(self._recipes, household.id)
        return [_model(stored, unused) for stored in recipes]

    async def get(self, household: Household, recipe_id: UUID) -> Recipe:
        stored = await self._recipes.get(household.id, recipe_id)
        if stored is None:
            raise not_found(NOT_FOUND)
        return _model(stored, await find_unused(self._recipes, household.id))

    async def create(self, household: Household, body: RecipeInput) -> Recipe:
        check_body(body, None)
        fields = await self._fields(household, body, merge_sides(body.sides, ()), favourite=False)
        try:
            stored = await save_named(self._recipes.create(household.id, fields), duplicate=_duplicate(fields.name))
        except UnknownIngredientError:
            raise unprocessable(UNKNOWN_INGREDIENT_SINCE) from None
        except DuplicateTagError:
            raise unprocessable(DUPLICATE_TAG) from None
        except UnknownSideError:
            raise unprocessable(UNKNOWN_SIDE_SINCE) from None
        return _model(stored, await find_unused(self._recipes, household.id))

    async def update(self, household: Household, recipe_id: UUID, body: RecipeInput) -> Recipe:
        check_body(body, recipe_id)
        # Locked FOR UPDATE before anything else, so a main saved at the same moment that adds this recipe as a side
        # waits, and then sees whether it is still a side.
        current = await self._recipes.get_locked(household.id, recipe_id, for_change=True)
        if current is None:
            raise not_found(NOT_FOUND)
        stored_sides = ()
        if body.sides and (before := await self._recipes.get(household.id, recipe_id)) is not None:
            stored_sides = before.sides
        sides = merge_sides(body.sides, stored_sides)
        fields = await self._fields(household, body, sides, favourite=current.favourite)
        try:
            stored = await save_named(
                self._recipes.update(household.id, recipe_id, fields),
                duplicate=_duplicate(fields.name),
                missing=NOT_FOUND,
            )
        except UnknownIngredientError:
            raise unprocessable(UNKNOWN_INGREDIENT_SINCE) from None
        except DuplicateTagError:
            raise unprocessable(DUPLICATE_TAG) from None
        except UnknownSideError:
            raise unprocessable(UNKNOWN_SIDE_SINCE) from None
        # Its name and emoji are in the calendar entries of its planned dinners.
        self._calendar_sync.wake(household.id)
        return _model(stored, await find_unused(self._recipes, household.id))

    async def delete(self, household: Household, recipe_id: UUID) -> None:
        """Delete a recipe (Decisions, "Deleting a recipe that's in use").

        A ready-made meal of it in the freezer makes it 409, and then no plan day changes. A side recipe is taken off
        every main's sides by the database (ON DELETE CASCADE), with no 409. Planned dinners never block a delete:
        from today on they lose their dinner, and earlier days keep it by name.
        """
        today = await self._plans.today()
        # Locked FOR UPDATE first. A plan being saved with this recipe holds it FOR KEY SHARE, and a ready-made meal
        # being saved holds it FOR SHARE, so both are waited for: the plan's new days are emptied below too, and the
        # new meal is counted.
        if await self._recipes.get_locked(household.id, recipe_id, for_change=True) is None:
            raise not_found(NOT_FOUND)
        if await self._freezer_meals.count_for_recipe(household.id, recipe_id):
            raise conflict(await self._in_use(household, recipe_id), code=ProblemCode.IN_USE)
        # Its eaten boxes (#20) are history only, so they go with it: a past freezer day of the recipe has no meals.
        await self._freezer_meals.delete_eaten_for_recipe(household.id, recipe_id)
        await self._plans.release_recipe(household.id, recipe_id, today)
        # The foreign keys still decide (see RecipeRepository.delete). A refused delete rolls the request back,
        # plan days included.
        try:
            deleted = await self._recipes.delete(household.id, recipe_id)
        except InUseError:
            raise conflict(await self._in_use(household, recipe_id), code=ProblemCode.IN_USE) from None
        if not deleted:
            raise AssertionError("The recipe to delete is gone, although it was locked.")
        # Its days from today on lost their dinner, so their calendar entries go.
        self._calendar_sync.wake(household.id)

    async def _in_use(self, household: Household, recipe_id: UUID) -> str:
        """The 409 detail for a delete."""
        if meals := await self._freezer_meals.count_for_recipe(household.id, recipe_id):
            return f"Recipe is still used by ready-made meals in the freezer: {meals}."
        return IN_USE

    async def _fields(
        self, household: Household, body: RecipeInput, sides: tuple[MainSide, ...], *, favourite: bool
    ) -> RecipeFields:
        """The recipe to store. `favourite` is what it is when the body leaves it out."""
        # Each line's ingredient is locked FOR SHARE until the request ends, so its base unit can't change (and it
        # can't be deleted) between this check and the save: IngredientService waits for the lock before it counts
        # the recipes that use it. It also keeps the protein flags read here until the recipe is saved.
        proteins: list[UUID] = []
        for index, line in enumerate(body.lines):
            ingredient = await self._ingredients.get_locked(household.id, line.ingredient_id, for_change=False)
            if ingredient is None:
                raise unprocessable(UNKNOWN_INGREDIENT.format(index=index))
            if ingredient.is_protein:
                proteins.append(ingredient.id)
        await self._lock_sides(household, [side.side for side in sides])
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
            leftover_friendly=body.leftover_friendly,
            freezable=body.freezable,
            special_tags=tuple(_special_tags(body)),
            main_protein_ingredient_id=choose_main_protein(body.main_protein_ingredient_id, proteins),
            emoji=_emoji(body),
            favourite=favourite if body.favourite is None else body.favourite,
            is_side=body.is_side,
            sides=sides,
        )

    async def _lock_sides(self, household: Household, sides: Sequence[PreferredSideFields]) -> None:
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
