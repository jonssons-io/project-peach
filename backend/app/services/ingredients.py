"""Ingredient service — the household's ingredient list and its freezer rules."""

from __future__ import annotations

from uuid import UUID

from app.generated.models import Ingredient, IngredientInput
from app.repositories.protocols import (
    IngredientFields,
    IngredientRepositoryProtocol,
    StoreCategoryRepositoryProtocol,
    StoredIngredient,
)
from app.services.errors import not_found, save_named, unprocessable
from app.services.household import Household

NOT_FOUND = "Ingredient not found."


def _model(stored: StoredIngredient) -> Ingredient:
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
            # TODO(#46): the protein fields are in the contract, but not stored until #46's implementation. Until
            # then they are accepted and ignored, and every ingredient answers as not a protein.
            "isProtein": False,
            "proteinFamilyId": None,
        }
    )


def _duplicate(name: str) -> str:
    return f"An ingredient named {name} already exists."


def check_freezer_settings(body: IngredientInput) -> None:
    """Freezer mode is set exactly when it can be frozen, and thaw days only when it can be frozen. 422 otherwise."""
    if body.can_be_frozen:
        if body.freezer_mode is None:
            raise unprocessable("freezerMode must be set when canBeFrozen is true.")
    elif body.freezer_mode is not None or body.thaw_days_ahead is not None:
        raise unprocessable("freezerMode and thawDaysAhead must be null when canBeFrozen is false.")


class IngredientService:
    def __init__(
        self, ingredient_repo: IngredientRepositoryProtocol, store_category_repo: StoreCategoryRepositoryProtocol
    ) -> None:
        self._ingredients = ingredient_repo
        self._store_categories = store_category_repo

    async def list(self, household: Household) -> list[Ingredient]:
        return [_model(stored) for stored in await self._ingredients.list_for_household(household.id)]

    async def create(self, household: Household, body: IngredientInput) -> Ingredient:
        fields = await self._fields(household, body)
        stored = await save_named(self._ingredients.create(household.id, fields), duplicate=_duplicate(fields.name))
        return _model(stored)

    async def update(self, household: Household, ingredient_id: UUID, body: IngredientInput) -> Ingredient:
        fields = await self._fields(household, body)
        stored = await save_named(
            self._ingredients.update(household.id, ingredient_id, fields),
            duplicate=_duplicate(fields.name),
            missing=NOT_FOUND,
        )
        return _model(stored)

    async def delete(self, household: Household, ingredient_id: UUID) -> None:
        # Nothing refers to ingredients yet. Once recipes, the freezer stash, plans or shopping lists do, an ingredient
        # that something in the household still uses is 409.
        if not await self._ingredients.delete(household.id, ingredient_id):
            raise not_found(NOT_FOUND)

    async def _fields(self, household: Household, body: IngredientInput) -> IngredientFields:
        check_freezer_settings(body)
        # Store categories can't be deleted yet, so the category can't disappear between this check and the save.
        # When deleting them is added, the save's foreign key violation should become this 422 too, not a 500.
        if not await self._store_categories.exists(household.id, body.store_category_id):
            raise unprocessable("storeCategoryId is not one of the household's store categories.")
        return IngredientFields(
            name=body.name,
            store_category_id=body.store_category_id,
            base_unit=body.base_unit,
            fresh=body.fresh,
            can_be_frozen=body.can_be_frozen,
            freezer_mode=body.freezer_mode,
            thaw_days_ahead=body.thaw_days_ahead,
        )
