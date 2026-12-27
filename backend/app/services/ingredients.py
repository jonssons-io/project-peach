"""Ingredient service — the household's ingredient list, with its freezer and protein rules."""

from __future__ import annotations

from uuid import UUID

from app.generated.models import Ingredient, IngredientInput, ProblemCode
from app.repositories.protocols import (
    FreezerPackRepositoryProtocol,
    IngredientFields,
    IngredientRepositoryProtocol,
    InUseError,
    ProteinFamilyRepositoryProtocol,
    RecipeRepositoryProtocol,
    StoreCategoryRepositoryProtocol,
    StoredIngredient,
    UnknownProteinFamilyError,
)
from app.services.calendar_trigger import CalendarSyncTriggerProtocol, NoCalendarSync
from app.services.errors import conflict, not_found, save_named, unprocessable
from app.services.household import Household
from app.services.unused import Unused, find_unused

NOT_FOUND = "Ingredient not found."
UNKNOWN_FAMILY = "proteinFamilyId is not one of the household's protein families."
IN_USE = "Ingredient is still used by something in the household."


def _model(stored: StoredIngredient, unused: Unused) -> Ingredient:
    return Ingredient.model_validate(
        {
            "id": stored.id,
            "name": stored.name,
            "storeCategoryId": stored.store_category_id,
            "baseUnit": stored.base_unit,
            "fresh": stored.fresh,
            "canBeFrozen": stored.can_be_frozen,
            "freezerMode": stored.freezer_mode,
            "thawDaysAhead": stored.thaw_days_ahead,
            "isProtein": stored.is_protein,
            "proteinFamilyId": stored.protein_family_id,
            "unused": unused.ingredient(stored.id),
        }
    )


def _duplicate(name: str) -> str:
    return f"An ingredient named {name} already exists."


def check_fresh_or_freezable(body: IngredientInput) -> None:
    """An ingredient is perishable, freezable or neither, never both. 422 freshAndFreezable otherwise.

    The table CHECK ingredients_fresh_or_freezable_check (018) holds the same rule.
    """
    if body.fresh and body.can_be_frozen:
        raise unprocessable(
            "fresh and canBeFrozen can't both be true: an ingredient is perishable, freezable or neither.",
            code=ProblemCode.FRESH_AND_FREEZABLE,
        )


def check_freezer_settings(body: IngredientInput) -> None:
    """Freezer mode is set exactly when it can be frozen, and thaw days only when it can be frozen. 422 otherwise."""
    if body.can_be_frozen:
        if body.freezer_mode is None:
            raise unprocessable("freezerMode must be set when canBeFrozen is true.")
    elif body.freezer_mode is not None or body.thaw_days_ahead is not None:
        raise unprocessable("freezerMode and thawDaysAhead must be null when canBeFrozen is false.")


def check_protein_settings(body: IngredientInput) -> None:
    """A protein has a family, and anything else has none. 422 otherwise."""
    if body.is_protein:
        if body.protein_family_id is None:
            raise unprocessable("proteinFamilyId must be set when isProtein is true.")
    elif body.protein_family_id is not None:
        raise unprocessable("proteinFamilyId must be null when isProtein is false.")


def _uses(recipes: list[str], packs: int, side_of: list[str] | None = None) -> str:
    """What uses an ingredient, for a 409 detail: "recipes: Baconwraps, Köttfärssås; a side of: Fläskfilé; freezer
    packs: 2", or ""."""
    uses = []
    if recipes:
        uses.append(f"recipes: {', '.join(recipes)}")
    if side_of:
        uses.append(f"a side of: {', '.join(side_of)}")
    if packs:
        uses.append(f"freezer packs: {packs}")
    return "; ".join(uses)


class IngredientService:
    def __init__(
        self,
        ingredient_repo: IngredientRepositoryProtocol,
        store_category_repo: StoreCategoryRepositoryProtocol,
        protein_family_repo: ProteinFamilyRepositoryProtocol,
        freezer_pack_repo: FreezerPackRepositoryProtocol,
        recipe_repo: RecipeRepositoryProtocol,
        *,
        calendar_sync: CalendarSyncTriggerProtocol | None = None,
    ) -> None:
        self._ingredients = ingredient_repo
        self._store_categories = store_category_repo
        self._protein_families = protein_family_repo
        self._freezer_packs = freezer_pack_repo
        self._recipes = recipe_repo
        # A changed thaw setting moves the thaw reminders (and, in #246, the thaw line of the calendar entries).
        self._calendar_sync = calendar_sync or NoCalendarSync()

    async def list(self, household: Household) -> list[Ingredient]:
        ingredients = await self._ingredients.list_for_household(household.id)
        unused = await find_unused(self._recipes, household.id)
        return [_model(stored, unused) for stored in ingredients]

    async def create(self, household: Household, body: IngredientInput) -> Ingredient:
        fields = await self._fields(household, body)
        try:
            stored = await save_named(self._ingredients.create(household.id, fields), duplicate=_duplicate(fields.name))
        except UnknownProteinFamilyError:
            raise unprocessable(UNKNOWN_FAMILY) from None
        return _model(stored, await find_unused(self._recipes, household.id))

    async def update(self, household: Household, ingredient_id: UUID, body: IngredientInput) -> Ingredient:
        fields = await self._fields(household, body)
        current = await self._ingredients.get_locked(household.id, ingredient_id, for_change=True)
        if current is None:
            raise not_found(NOT_FOUND)
        await self._check_uses(household, current, fields)
        try:
            stored = await save_named(
                self._ingredients.update(household.id, ingredient_id, fields),
                duplicate=_duplicate(fields.name),
                missing=NOT_FOUND,
            )
        except UnknownProteinFamilyError:
            raise unprocessable(UNKNOWN_FAMILY) from None
        if (current.can_be_frozen, current.thaw_days_ahead) != (fields.can_be_frozen, fields.thaw_days_ahead):
            self._calendar_sync.wake(household.id)
        return _model(stored, await find_unused(self._recipes, household.id))

    async def delete(self, household: Household, ingredient_id: UUID) -> None:
        # The foreign keys decide whether something uses it (see IngredientRepository.delete), so a use saved at the
        # same moment is still a 409. The counts only word the answer.
        try:
            deleted = await self._ingredients.delete(household.id, ingredient_id)
        except InUseError:
            raise conflict(await self._in_use(household, ingredient_id), code=ProblemCode.IN_USE) from None
        if not deleted:
            raise not_found(NOT_FOUND)

    async def _in_use(self, household: Household, ingredient_id: UUID) -> str:
        """The 409 detail for a delete. Plans and shopping lists add what of theirs uses it."""
        recipes = await self._recipes.names_using_ingredient(household.id, ingredient_id)
        side_of = await self._recipes.names_with_ingredient_side(household.id, ingredient_id)
        packs = await self._freezer_packs.count_for_ingredient(household.id, ingredient_id)
        if uses := _uses(recipes, packs, side_of):
            return f"Ingredient is still used by {uses}."
        return IN_USE

    async def _check_uses(self, household: Household, current: StoredIngredient, fields: IngredientFields) -> None:
        """409 if what uses the ingredient rules out the change. Amounts and sizes aren't converted between units.

        The caller has locked the ingredient FOR UPDATE, and saving a pack or a recipe line locks it FOR SHARE, so no
        use can be added between these counts and the save.
        """
        if fields.can_be_frozen and fields.base_unit == current.base_unit:
            return
        packs = await self._freezer_packs.count_for_ingredient(household.id, current.id)
        if not fields.can_be_frozen and packs:
            raise conflict(
                f"canBeFrozen can't become false while the ingredient is used by freezer packs: {packs}.",
                code=ProblemCode.FROZEN_IN_USE,
            )
        if fields.base_unit == current.base_unit:
            return
        recipes = await self._recipes.names_using_ingredient(household.id, current.id)
        # A side without an amount has nothing in the old unit.
        side_of = await self._recipes.names_with_ingredient_side(household.id, current.id, with_amount=True)
        if uses := _uses(recipes, packs, side_of):
            raise conflict(
                f"baseUnit can't change while the ingredient is used by {uses}.", code=ProblemCode.UNIT_IN_USE
            )

    async def _fields(self, household: Household, body: IngredientInput) -> IngredientFields:
        # First of the body rules, and before update's 409s, as the contract says.
        check_fresh_or_freezable(body)
        check_freezer_settings(body)
        check_protein_settings(body)
        # Store categories can't be deleted yet, so the category can't disappear between this check and the save.
        # When deleting them is added, the save's foreign key violation should become this 422 too, not a 500.
        if not await self._store_categories.exists(household.id, body.store_category_id):
            raise unprocessable("storeCategoryId is not one of the household's store categories.")
        # A family deleted between this check and the save is caught by the foreign key, and is this 422 too.
        if body.protein_family_id is not None and not await self._protein_families.exists(
            household.id, body.protein_family_id
        ):
            raise unprocessable(UNKNOWN_FAMILY)
        return IngredientFields(
            name=body.name,
            store_category_id=body.store_category_id,
            base_unit=body.base_unit,
            fresh=body.fresh,
            can_be_frozen=body.can_be_frozen,
            freezer_mode=body.freezer_mode,
            thaw_days_ahead=body.thaw_days_ahead,
            is_protein=body.is_protein,
            protein_family_id=body.protein_family_id,
        )
