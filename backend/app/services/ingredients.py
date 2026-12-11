"""Ingredient service — the household's ingredient list and its freezer rules."""

from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException, status

from app.generated.models import Ingredient, IngredientInput
from app.repositories.protocols import (
    DuplicateNameError,
    IngredientFields,
    IngredientRepositoryProtocol,
    StoreCategoryRepositoryProtocol,
    StoredIngredient,
)
from app.services.household import Household
from app.services.names import clean_name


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
        }
    )


def _unprocessable(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail)


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ingredient not found.")


def _duplicate(name: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"An ingredient named {name} already exists.")


def check_freezer_settings(body: IngredientInput) -> None:
    """Freezer mode is set exactly when it can be frozen, and thaw days only when it can be frozen. 422 otherwise."""
    if body.can_be_frozen:
        if body.freezer_mode is None:
            raise _unprocessable("freezerMode must be set when canBeFrozen is true.")
    elif body.freezer_mode is not None or body.thaw_days_ahead is not None:
        raise _unprocessable("freezerMode and thawDaysAhead must be null when canBeFrozen is false.")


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
        try:
            return _model(await self._ingredients.create(household.id, fields))
        except DuplicateNameError:
            raise _duplicate(fields.name) from None

    async def update(self, household: Household, ingredient_id: UUID, body: IngredientInput) -> Ingredient:
        fields = await self._fields(household, body)
        try:
            stored = await self._ingredients.update(household.id, ingredient_id, fields)
        except DuplicateNameError:
            raise _duplicate(fields.name) from None
        if stored is None:
            raise _not_found()
        return _model(stored)

    async def delete(self, household: Household, ingredient_id: UUID) -> None:
        # Nothing refers to ingredients yet. Once recipes, the freezer stash, plans or shopping lists do, an ingredient
        # that something in the household still uses is 409.
        if not await self._ingredients.delete(household.id, ingredient_id):
            raise _not_found()

    async def _fields(self, household: Household, body: IngredientInput) -> IngredientFields:
        name = clean_name(body.name)
        check_freezer_settings(body)
        if not await self._store_categories.exists(household.id, body.store_category_id):
            raise _unprocessable("storeCategoryId is not one of the household's store categories.")
        return IngredientFields(
            name=name,
            store_category_id=body.store_category_id,
            base_unit=body.base_unit.value,
            fresh=body.fresh,
            can_be_frozen=body.can_be_frozen,
            freezer_mode=None if body.freezer_mode is None else body.freezer_mode.value,
            thaw_days_ahead=body.thaw_days_ahead,
        )
