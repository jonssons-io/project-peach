"""Protein family repository — concrete implementation."""

from __future__ import annotations

from dataclasses import asdict
from uuid import UUID

from sqlalchemy import delete, exists, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ProteinFamily
from app.repositories.names import FOREIGN_KEY_VIOLATION, SORT_COLLATION, execute_unique, is_violation
from app.repositories.protocols import InUseError, ProteinFamilyFields, StoredProteinFamily

NAME_INDEX = "protein_families_household_name_key"
# The ingredients' foreign key to their family (006-protein-families). Deleting a family an ingredient is in breaks it.
INGREDIENT_FAMILY_KEY = "ingredients_protein_family_fkey"

_COLUMNS = (ProteinFamily.id, ProteinFamily.name, ProteinFamily.emoji)


def _stored(row) -> StoredProteinFamily:
    return StoredProteinFamily(id=row.id, name=row.name, emoji=row.emoji)


class ProteinFamilyRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_for_household(self, household_id: str) -> list[StoredProteinFamily]:
        result = await self._session.execute(
            select(*_COLUMNS)
            .where(ProteinFamily.household_id == household_id)
            .order_by(ProteinFamily.name.collate(SORT_COLLATION), ProteinFamily.id)
        )
        return [_stored(row) for row in result]

    async def exists(self, household_id: str, protein_family_id: UUID) -> bool:
        return bool(
            await self._session.scalar(
                select(
                    exists().where(ProteinFamily.id == protein_family_id, ProteinFamily.household_id == household_id)
                )
            )
        )

    async def create(self, household_id: str, fields: ProteinFamilyFields) -> StoredProteinFamily:
        stmt = insert(ProteinFamily).values(household_id=household_id, **asdict(fields)).returning(*_COLUMNS)
        return _stored(await execute_unique(self._session, stmt, NAME_INDEX))

    async def update(
        self, household_id: str, protein_family_id: UUID, fields: ProteinFamilyFields
    ) -> StoredProteinFamily | None:
        stmt = (
            update(ProteinFamily)
            .where(ProteinFamily.id == protein_family_id, ProteinFamily.household_id == household_id)
            .values(**asdict(fields), updated_at=func.now())
            .returning(*_COLUMNS)
        )
        row = await execute_unique(self._session, stmt, NAME_INDEX)
        return None if row is None else _stored(row)

    async def delete(self, household_id: str, protein_family_id: UUID) -> bool:
        # The foreign key decides whether the family is in use, so an ingredient saved into it at the same moment
        # still gives InUseError rather than a dangling reference. The savepoint keeps the request's transaction usable.
        stmt = (
            delete(ProteinFamily)
            .where(ProteinFamily.id == protein_family_id, ProteinFamily.household_id == household_id)
            .returning(ProteinFamily.id)
        )
        try:
            async with self._session.begin_nested():
                row = (await self._session.execute(stmt)).one_or_none()
        except IntegrityError as exc:
            if is_violation(exc, FOREIGN_KEY_VIOLATION, INGREDIENT_FAMILY_KEY):
                raise InUseError from exc
            raise
        return row is not None
