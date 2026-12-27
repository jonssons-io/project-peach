"""Shopping list repository — concrete implementation (032-shopping-lists)."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from datetime import date
from uuid import UUID

from sqlalchemy import and_, delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.expression import collate

from app.db.models import Plan, PlanDay, ShoppingItem, ShoppingList, ShoppingShopper, StoreCategory
from app.repositories.names import SORT_COLLATION
from app.repositories.protocols import (
    ACTIVE_STATUS,
    HAND_STATUS,
    StoredShopper,
    StoredShoppingItem,
    StoredShoppingList,
)

_ITEM_COLUMNS = (
    ShoppingItem.id,
    ShoppingItem.list_id,
    ShoppingItem.ingredient_id,
    ShoppingItem.name,
    ShoppingItem.unit,
    ShoppingItem.store_category_id,
    ShoppingItem.planned,
    ShoppingItem.adjust,
    ShoppingItem.settled,
    ShoppingItem.status,
    ShoppingItem.at_home_amount,
    ShoppingItem.origin,
    ShoppingItem.bought,
    ShoppingItem.previously_bought,
    ShoppingItem.used,
)
_UPDATABLE = {column.key for column in _ITEM_COLUMNS} - {"id", "origin"}


class ShoppingRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def lock_lists(self, household_id: str, list_ids: Collection[UUID] | None = None) -> list[StoredShoppingList]:
        query = select(ShoppingList.id).where(ShoppingList.household_id == household_id)
        if list_ids is not None:
            query = query.where(ShoppingList.id.in_(list_ids))
        await self._session.execute(query.order_by(ShoppingList.id).with_for_update())
        # Read after the locks, so what a writer that held them committed is seen.
        return await self.lists(household_id, list_ids)

    async def lists(self, household_id: str, list_ids: Collection[UUID] | None = None) -> list[StoredShoppingList]:
        read = select(
            ShoppingList.id,
            ShoppingList.plan_id,
            ShoppingList.kind,
            ShoppingList.shopping_day,
            ShoppingList.first_day,
            ShoppingList.last_day,
            ShoppingList.needs,
        ).where(ShoppingList.household_id == household_id)
        if list_ids is not None:
            read = read.where(ShoppingList.id.in_(list_ids))
        result = await self._session.execute(read.order_by(ShoppingList.shopping_day, ShoppingList.id))
        return [StoredShoppingList(*row) for row in result]

    async def items(self, household_id: str, list_ids: Collection[UUID] | None = None) -> list[StoredShoppingItem]:
        query = select(*_ITEM_COLUMNS).where(ShoppingItem.household_id == household_id)
        if list_ids is not None:
            query = query.where(ShoppingItem.list_id.in_(list_ids))
        result = await self._session.execute(
            query.order_by(collate(ShoppingItem.name, SORT_COLLATION), ShoppingItem.id)
        )
        return [StoredShoppingItem(*row) for row in result]

    async def create_lists(
        self, household_id: str, lists: Sequence[tuple[UUID, UUID | None, str, date, date, date]]
    ) -> None:
        self._session.add_all(
            ShoppingList(
                id=list_id,
                household_id=household_id,
                plan_id=plan_id,
                kind=kind,
                shopping_day=day,
                first_day=first,
                last_day=last,
            )
            for list_id, plan_id, kind, day, first, last in lists
        )
        await self._session.flush()

    async def update_list(
        self,
        household_id: str,
        list_id: UUID,
        plan_id: UUID | None,
        shopping_day: date,
        first_day: date,
        last_day: date,
    ) -> None:
        await self._session.execute(
            update(ShoppingList)
            .where(ShoppingList.household_id == household_id, ShoppingList.id == list_id)
            .values(plan_id=plan_id, shopping_day=shopping_day, first_day=first_day, last_day=last_day)
        )

    async def set_needs(self, household_id: str, list_id: UUID, needs: Mapping[str, Mapping[str, str]]) -> None:
        await self._session.execute(
            update(ShoppingList)
            .where(ShoppingList.household_id == household_id, ShoppingList.id == list_id)
            .values(needs=needs)
        )

    async def delete_lists(self, household_id: str, list_ids: Collection[UUID]) -> None:
        if list_ids:
            await self._session.execute(
                delete(ShoppingList).where(ShoppingList.household_id == household_id, ShoppingList.id.in_(list_ids))
            )

    async def insert_items(self, household_id: str, items: Sequence[StoredShoppingItem]) -> None:
        self._session.add_all(
            ShoppingItem(
                id=item.id,
                household_id=household_id,
                list_id=item.list_id,
                ingredient_id=item.ingredient_id,
                name=item.name,
                unit=item.unit,
                store_category_id=item.store_category_id,
                planned=item.planned,
                adjust=item.adjust,
                settled=item.settled,
                status=item.status,
                at_home_amount=item.at_home_amount,
                origin=item.origin,
                bought=item.bought,
                previously_bought=item.previously_bought,
                used=item.used,
            )
            for item in items
        )
        await self._session.flush()

    async def add_extra(self, household_id: str, item: StoredShoppingItem) -> bool:
        # ON CONFLICT: the same id added at the same moment on another list is a replay, not an error that would
        # poison the transaction.
        result = await self._session.execute(
            insert(ShoppingItem)
            .values(
                id=item.id,
                household_id=household_id,
                list_id=item.list_id,
                ingredient_id=None,
                name=item.name,
                unit=item.unit,
                store_category_id=item.store_category_id,
                planned=item.planned,
                adjust=item.adjust,
                settled=item.settled,
                status=item.status,
                at_home_amount=None,
                origin="extra",
            )
            .on_conflict_do_nothing(index_elements=[ShoppingItem.household_id, ShoppingItem.id])
            .returning(ShoppingItem.id)
        )
        return result.first() is not None

    async def has_store_category(self, household_id: str, category_id: UUID) -> bool:
        result = await self._session.execute(
            select(StoreCategory.id).where(StoreCategory.household_id == household_id, StoreCategory.id == category_id)
        )
        return result.first() is not None

    async def update_item(self, household_id: str, item_id: UUID, **fields: object) -> None:
        unknown = set(fields) - _UPDATABLE
        if unknown:
            raise ValueError(f"Not a shopping item column to update: {sorted(unknown)}")
        await self._session.execute(
            update(ShoppingItem)
            .where(ShoppingItem.household_id == household_id, ShoppingItem.id == item_id)
            .values(**fields)
        )

    async def delete_items(self, household_id: str, item_ids: Collection[UUID]) -> None:
        if item_ids:
            await self._session.execute(
                delete(ShoppingItem).where(ShoppingItem.household_id == household_id, ShoppingItem.id.in_(item_ids))
            )

    async def shoppers(self, household_id: str, list_ids: Collection[UUID] | None = None) -> list[StoredShopper]:
        query = select(
            ShoppingShopper.list_id, ShoppingShopper.member_id, ShoppingShopper.name, ShoppingShopper.done
        ).where(ShoppingShopper.household_id == household_id)
        if list_ids is not None:
            query = query.where(ShoppingShopper.list_id.in_(list_ids))
        result = await self._session.execute(query.order_by(ShoppingShopper.started_at, ShoppingShopper.member_id))
        return [StoredShopper(*row) for row in result]

    async def add_shopper(self, household_id: str, list_id: UUID, member_id: str, name: str) -> None:
        # ON CONFLICT: the list is locked, so a row is not expected; this keeps a stray one from poisoning the request.
        await self._session.execute(
            insert(ShoppingShopper)
            .values(household_id=household_id, list_id=list_id, member_id=member_id, name=name, done=False)
            .on_conflict_do_nothing(index_elements=[ShoppingShopper.list_id, ShoppingShopper.member_id])
        )

    async def set_shopper_done(self, household_id: str, list_id: UUID, member_id: str, done: bool) -> None:
        await self._session.execute(
            update(ShoppingShopper)
            .where(
                ShoppingShopper.household_id == household_id,
                ShoppingShopper.list_id == list_id,
                ShoppingShopper.member_id == member_id,
            )
            .values(done=done)
        )

    async def delete_shoppers(self, household_id: str, list_id: UUID) -> None:
        await self._session.execute(
            delete(ShoppingShopper).where(
                ShoppingShopper.household_id == household_id, ShoppingShopper.list_id == list_id
            )
        )

    async def households_to_rebuild(self, today: date) -> list[str]:
        active = select(Plan.household_id).where(Plan.status == ACTIVE_STATUS, Plan.last_day >= today)
        # Hand-added dinners from today on make lists too, with no plan.
        hand = (
            select(PlanDay.household_id)
            .join(Plan, and_(Plan.id == PlanDay.plan_id, Plan.household_id == PlanDay.household_id))
            .where(Plan.status == HAND_STATUS, PlanDay.day >= today, PlanDay.recipe_id.is_not(None))
        )
        listed = select(ShoppingList.household_id)
        result = await self._session.execute(active.union(hand, listed))
        return [row[0] for row in result]
