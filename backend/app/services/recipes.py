"""Recipe service — the household's recipes, typed in by hand, and the rules for their lines, tags and main protein."""

from __future__ import annotations

from decimal import Decimal
from urllib.parse import urlsplit
from uuid import UUID

from app.generated.models import Recipe, RecipeInput
from app.repositories.protocols import (
    DuplicateTagError,
    IngredientRepositoryProtocol,
    RecipeFields,
    RecipeLineFields,
    RecipeRepositoryProtocol,
    StoredRecipe,
    UnknownIngredientError,
)
from app.services.errors import not_found, save_named, unprocessable
from app.services.household import Household
from app.services.protein_families import is_single_emoji

NOT_FOUND = "Recipe not found."
UNKNOWN_INGREDIENT = "lines[{index}].ingredientId is not one of the household's ingredients."
UNKNOWN_INGREDIENT_SINCE = "A line's ingredient is no longer one of the household's ingredients."
DUPLICATE_TAG = "specialTags has the same tag twice. Each tag is listed once, and case is ignored."
MAIN_PROTEIN_NOT_NULL = "mainProteinIngredientId must be null: none of the recipe's ingredients is a protein."
MAIN_PROTEIN_NOT_A_PROTEIN = "mainProteinIngredientId must be one of the recipe's ingredients that is a protein."
MAIN_PROTEIN_REQUIRED = "mainProteinIngredientId is required: several of the recipe's ingredients are proteins."


def main_protein(chosen: UUID | None, proteins: tuple[UUID, ...]) -> UUID | None:
    """The main protein as the API answers it, from the household's choice and the lines that are proteins now.

    The choice while it is still a protein line, otherwise the first protein line in the recipe's order, or None
    when no line is a protein. A recipe whose ingredients changed after it was saved still gets one.
    """
    if chosen in proteins:
        return chosen
    return proteins[0] if proteins else None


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
            "leftoverFriendly": stored.leftover_friendly,
            "freezable": stored.freezable,
            "specialTags": list(stored.special_tags),
            "mainProteinIngredientId": main_protein(stored.main_protein_ingredient_id, stored.protein_ingredient_ids),
            "emoji": stored.emoji,
            # TODO(#52): isSide and sides are in the contract, but not stored until #52's implementation. Until then
            # they are accepted and ignored, and every recipe answers as a main with no sides.
            "isSide": False,
            "sides": [],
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
        fields = await self._fields(household, body)
        try:
            stored = await save_named(self._recipes.create(household.id, fields), duplicate=_duplicate(fields.name))
        except UnknownIngredientError:
            raise unprocessable(UNKNOWN_INGREDIENT_SINCE) from None
        except DuplicateTagError:
            raise unprocessable(DUPLICATE_TAG) from None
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
        except DuplicateTagError:
            raise unprocessable(DUPLICATE_TAG) from None
        return _model(stored)

    async def delete(self, household: Household, recipe_id: UUID) -> None:
        # Nothing refers to recipes yet. Once sides (#52), the freezer stash or plans do, a recipe that something in
        # the household still uses is 409.
        if not await self._recipes.delete(household.id, recipe_id):
            raise not_found(NOT_FOUND)

    async def _fields(self, household: Household, body: RecipeInput) -> RecipeFields:
        check_lines(body)
        source_url = _blank_to_none(body.source_url)
        check_source_url(source_url)
        special_tags = [tag.root for tag in body.special_tags]
        check_special_tags(special_tags)
        emoji = None if body.emoji is None else body.emoji.root
        check_emoji(emoji)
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
            leftover_friendly=body.leftover_friendly,
            freezable=body.freezable,
            special_tags=tuple(special_tags),
            main_protein_ingredient_id=choose_main_protein(body.main_protein_ingredient_id, proteins),
            emoji=emoji,
        )
