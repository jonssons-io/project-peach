"""Usual item repository — concrete implementation (026-usual-items)."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import Executable
from sqlalchemy.sql.expression import collate

from app.db.models import UsualItem
from app.generated.models import BaseUnit
from app.repositories.names import FOREIGN_KEY_VIOLATION, SORT_COLLATION, execute_unique, is_violation
from app.repositories.protocols import StoredUsualItem, UnknownStoreCategoryError

NAME_INDEX = "usual_items_household_name_key"
CATEGORY_FKEY = "usual_items_store_category_fkey"
_COLUMNS = (UsualItem.id, UsualItem.name, UsualItem.store_category_id, UsualItem.unit)


def _stored(row) -> StoredUsualItem:
    return StoredUsualItem(
        id=row.id,
        name=row.name,
        store_category_id=row.store_category_id,
        unit=None if row.unit is None else BaseUnit(row.unit),
    )


def _value(unit: BaseUnit | None) -> str | None:
    return None if unit is None else unit.value


class UsualItemRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_for_household(self, household_id: str) -> list[StoredUsualItem]:
        result = await self._session.execute(
            select(*_COLUMNS)
            .where(UsualItem.household_id == household_id)
            .order_by(collate(UsualItem.name, SORT_COLLATION), UsualItem.id)
        )
        return [_stored(row) for row in result]

    async def get(self, household_id: str, item_id: UUID) -> StoredUsualItem | None:
        row = (
            await self._session.execute(
                select(*_COLUMNS).where(UsualItem.household_id == household_id, UsualItem.id == item_id)
            )
        ).one_or_none()
        return None if row is None else _stored(row)

    async def create(
        self, household_id: str, item_id: UUID, name: str, store_category_id: UUID | None, unit: BaseUnit | None
    ) -> StoredUsualItem | None:
        # ON CONFLICT on the key only: another request that adds the same id a moment earlier makes this one wait for
        # it, then do nothing. A clash on the name index still raises, and answers 409.
        stmt = (
            insert(UsualItem)
            .values(
                id=item_id, household_id=household_id, name=name, store_category_id=store_category_id, unit=_value(unit)
            )
            .on_conflict_do_nothing(index_elements=[UsualItem.household_id, UsualItem.id])
            .returning(*_COLUMNS)
        )
        row = await self._execute(stmt)
        return None if row is None else _stored(row)

    async def update(
        self, household_id: str, item_id: UUID, name: str, store_category_id: UUID | None, unit: BaseUnit | None
    ) -> StoredUsualItem | None:
        stmt = (
            update(UsualItem)
            .where(UsualItem.household_id == household_id, UsualItem.id == item_id)
            .values(name=name, store_category_id=store_category_id, unit=_value(unit), updated_at=func.now())
            .returning(*_COLUMNS)
        )
        row = await self._execute(stmt)
        return None if row is None else _stored(row)

    async def delete(self, household_id: str, item_id: UUID) -> bool:
        result = await self._session.execute(
            delete(UsualItem)
            .where(UsualItem.household_id == household_id, UsualItem.id == item_id)
            .returning(UsualItem.id)
        )
        return result.one_or_none() is not None

    async def _execute(self, stmt: Executable):
        try:
            return await execute_unique(self._session, stmt, NAME_INDEX)
        except IntegrityError as exc:
            if is_violation(exc, FOREIGN_KEY_VIOLATION, CATEGORY_FKEY):
                raise UnknownStoreCategoryError from exc
            raise
