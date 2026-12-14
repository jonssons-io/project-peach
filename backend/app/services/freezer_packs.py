"""Freezer pack service — the packs in the household's freezer, and which ingredients may have them."""

from __future__ import annotations

from itertools import groupby
from uuid import UUID

from app.generated.models import FreezerPack, FreezerPackGroup, FreezerPackInput
from app.repositories.protocols import (
    FreezerPackFields,
    FreezerPackRepositoryProtocol,
    IngredientRepositoryProtocol,
    StoredFreezerPack,
)
from app.services.errors import not_found, unprocessable
from app.services.household import Household

NOT_FOUND = "Freezer pack not found."


def _model(stored: StoredFreezerPack) -> FreezerPack:
    return FreezerPack.model_validate(
        {
            "id": stored.id,
            "ingredientId": stored.ingredient_id,
            "size": stored.size,
            "addedOn": stored.added_on,
            # TODO(#20): what the active plan holds of the pack.
            "heldAmount": 0,
        }
    )


class FreezerPackService:
    def __init__(
        self, freezer_pack_repo: FreezerPackRepositoryProtocol, ingredient_repo: IngredientRepositoryProtocol
    ) -> None:
        self._packs = freezer_pack_repo
        self._ingredients = ingredient_repo

    async def list(self, household: Household) -> list[FreezerPackGroup]:
        """One group per ingredient, in the order the repository gives: ingredient name A–Ö, then oldest first."""
        stored = await self._packs.list_for_household(household.id)
        return [
            FreezerPackGroup(ingredientId=ingredient_id, packs=[_model(pack) for pack in packs])
            for ingredient_id, packs in groupby(stored, key=lambda pack: pack.ingredient_id)
        ]

    async def create(self, household: Household, body: FreezerPackInput) -> FreezerPack:
        fields = await self._fields(household, body)
        return _model(await self._packs.create(household.id, fields))

    async def update(self, household: Household, pack_id: UUID, body: FreezerPackInput) -> FreezerPack:
        fields = await self._fields(household, body)
        stored = await self._packs.update(household.id, pack_id, fields)
        if stored is None:
            raise not_found(NOT_FOUND)
        return _model(stored)

    async def delete(self, household: Household, pack_id: UUID) -> None:
        if not await self._packs.delete(household.id, pack_id):
            raise not_found(NOT_FOUND)

    async def _fields(self, household: Household, body: FreezerPackInput) -> FreezerPackFields:
        # Locked FOR SHARE until the request's transaction ends, so the ingredient can't stop being freezable, or be
        # deleted, between this check and the save. IngredientService locks it FOR UPDATE before those changes.
        ingredient = await self._ingredients.get_locked(household.id, body.ingredient_id, for_change=False)
        if ingredient is None:
            raise unprocessable("ingredientId is not one of the household's ingredients.")
        if not ingredient.can_be_frozen:
            raise unprocessable(f"{ingredient.name} can't be frozen: canBeFrozen is false.")
        return FreezerPackFields(ingredient_id=body.ingredient_id, size=body.size)
