"""Usual item service — the household's usual items, with ids chosen by the client."""

from __future__ import annotations

from uuid import UUID

from app.generated.models import ProblemCode, UsualItem, UsualItemCreateInput, UsualItemInput
from app.repositories.protocols import (
    DuplicateNameError,
    StoreCategoryRepositoryProtocol,
    StoredUsualItem,
    UnknownStoreCategoryError,
    UsualItemRepositoryProtocol,
)
from app.services.errors import conflict, not_found, save_named, unprocessable
from app.services.household import Household

NOT_FOUND = "Usual item not found."


def _model(stored: StoredUsualItem) -> UsualItem:
    # TODO(#264): the contract has `unit`, the implementation PR stores it. Until then every item answers null and a
    # `unit` in a request body is accepted and ignored.
    return UsualItem.model_validate(
        {"id": stored.id, "name": stored.name, "storeCategoryId": stored.store_category_id, "unit": None}
    )


def _duplicate(name: str) -> str:
    return f"A usual item named {name} already exists."


def _unknown_category(category_id: UUID | None) -> str:
    return f"storeCategoryId is not one of the household's store categories: {category_id}."


class UsualItemService:
    def __init__(self, repo: UsualItemRepositoryProtocol, store_category_repo: StoreCategoryRepositoryProtocol) -> None:
        self._repo = repo
        self._store_categories = store_category_repo

    async def list(self, household: Household) -> list[UsualItem]:
        return [_model(stored) for stored in await self._repo.list_for_household(household.id)]

    async def create(self, household: Household, body: UsualItemCreateInput) -> tuple[UsualItem, bool]:
        """The item, and whether it was added. An id the household already has is returned as it is, whatever the body
        says: a replay never changes anything."""
        existing = await self._repo.get(household.id, body.id)
        if existing is not None:
            return _model(existing), False
        await self._check_category(household, body.store_category_id)
        try:
            stored = await self._repo.create(household.id, body.id, body.name, body.store_category_id)
        except DuplicateNameError:
            raise conflict(_duplicate(body.name), code=ProblemCode.DUPLICATE_NAME) from None
        except UnknownStoreCategoryError:
            raise unprocessable(_unknown_category(body.store_category_id)) from None
        if stored is not None:
            return _model(stored), True
        # Another request added this id a moment ago (the repository waited for it): this one is a replay.
        existing = await self._repo.get(household.id, body.id)
        if existing is None:
            raise AssertionError("A usual item that was just added is gone.")
        return _model(existing), False

    async def update(self, household: Household, item_id: UUID, body: UsualItemInput) -> UsualItem:
        if await self._repo.get(household.id, item_id) is None:
            raise not_found(NOT_FOUND)
        await self._check_category(household, body.store_category_id)
        try:
            stored = await save_named(
                self._repo.update(household.id, item_id, body.name, body.store_category_id),
                duplicate=_duplicate(body.name),
                missing=NOT_FOUND,
            )
        except UnknownStoreCategoryError:
            raise unprocessable(_unknown_category(body.store_category_id)) from None
        return _model(stored)

    async def delete(self, household: Household, item_id: UUID) -> None:
        if not await self._repo.delete(household.id, item_id):
            raise not_found(NOT_FOUND)

    async def _check_category(self, household: Household, category_id: UUID | None) -> None:
        if category_id is not None and not await self._store_categories.exists(household.id, category_id):
            raise unprocessable(_unknown_category(category_id))
