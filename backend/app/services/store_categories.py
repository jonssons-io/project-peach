"""Store category service — the household's own store categories (aisles), in its store order."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from uuid import UUID

from app.generated.models import StoreCategory, StoreCategoryInput
from app.repositories.protocols import StoreCategoryRepositoryProtocol, StoredStoreCategory
from app.services.errors import save_named, unprocessable
from app.services.household import Household

NOT_FOUND = "Store category not found."


def _model(stored: StoredStoreCategory) -> StoreCategory:
    return StoreCategory(id=stored.id, name=stored.name)


def _duplicate(name: str) -> str:
    return f"A store category named {name} already exists."


def _order_problem(ids: Sequence[UUID], current: Sequence[UUID]) -> str | None:
    """Why ids isn't every one of the household's categories (current, in store order) once, or None if it is."""
    listed = Counter(ids)
    parts = [
        f"{label}: {', '.join(str(i) for i in found)}."
        for label, found in (
            ("Missing", [i for i in current if i not in listed]),
            ("Unknown", [i for i in listed if i not in set(current)]),
            ("Listed twice", [i for i, n in listed.items() if n > 1]),
        )
        if found
    ]
    if not parts:
        return None
    return " ".join(["The order must list each of the household's store categories once.", *parts])


class StoreCategoryService:
    def __init__(self, repo: StoreCategoryRepositoryProtocol) -> None:
        self._repo = repo

    async def list(self, household: Household) -> list[StoreCategory]:
        return [_model(stored) for stored in await self._repo.list_for_household(household.id)]

    async def create(self, household: Household, body: StoreCategoryInput) -> StoreCategory:
        # The order's lock: a create and a reorder at the same moment take turns, so the new category goes last.
        await self._repo.lock_order(household.id)
        stored = await save_named(self._repo.create(household.id, body.name), duplicate=_duplicate(body.name))
        return _model(stored)

    async def rename(self, household: Household, store_category_id: UUID, body: StoreCategoryInput) -> StoreCategory:
        stored = await save_named(
            self._repo.rename(household.id, store_category_id, body.name),
            duplicate=_duplicate(body.name),
            missing=NOT_FOUND,
        )
        return _model(stored)

    async def set_order(self, household: Household, ids: Sequence[UUID]) -> list[StoreCategory]:
        # Read the categories only once the order is locked: a category another member added a moment ago is then
        # either seen (and missing from ids, so 422) or added after this order (and last).
        await self._repo.lock_order(household.id)
        current = [stored.id for stored in await self._repo.list_for_household(household.id)]
        problem = _order_problem(ids, current)
        if problem is not None:
            raise unprocessable(problem)
        await self._repo.set_order(household.id, ids)
        return await self.list(household)
