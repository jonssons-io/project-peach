"""Ingredient repository — concrete implementation."""

from __future__ import annotations

from dataclasses import asdict
from uuid import UUID

from sqlalchemy import Executable, Row, delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Ingredient
from app.generated.models import BaseUnit, FreezerMode
from app.repositories.freezer_packs import PACK_INGREDIENT_KEY
from app.repositories.names import FOREIGN_KEY_VIOLATION, SORT_COLLATION, execute_unique, is_violation
from app.repositories.protein_families import INGREDIENT_FAMILY_KEY
from app.repositories.protocols import IngredientFields, InUseError, StoredIngredient, UnknownProteinFamilyError
from app.repositories.recipes import LINE_INGREDIENT_KEY, SIDE_INGREDIENT_KEY

NAME_INDEX = "ingredients_household_name_key"
# The foreign keys of everything that refers to an ingredient. Deleting one they point at is InUseError.
USED_BY_KEYS = (PACK_INGREDIENT_KEY, LINE_INGREDIENT_KEY, SIDE_INGREDIENT_KEY)

_COLUMNS = (
    Ingredient.id,
    Ingredient.name,
    Ingredient.store_category_id,
    Ingredient.base_unit,
    Ingredient.fresh,
    Ingredient.can_be_frozen,
    Ingredient.freezer_mode,
    Ingredient.thaw_days_ahead,
    Ingredient.is_protein,
    Ingredient.protein_family_id,
)


def _stored(row) -> StoredIngredient:
    return StoredIngredient(
        id=row.id,
        name=row.name,
        store_category_id=row.store_category_id,
        base_unit=BaseUnit(row.base_unit),
        fresh=row.fresh,
        can_be_frozen=row.can_be_frozen,
        freezer_mode=None if row.freezer_mode is None else FreezerMode(row.freezer_mode),
        thaw_days_ahead=row.thaw_days_ahead,
        is_protein=row.is_protein,
        protein_family_id=row.protein_family_id,
    )


class IngredientRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_for_household(self, household_id: str) -> list[StoredIngredient]:
        result = await self._session.execute(
            select(*_COLUMNS)
            .where(Ingredient.household_id == household_id)
            .order_by(Ingredient.name.collate(SORT_COLLATION), Ingredient.id)
        )
        return [_stored(row) for row in result]

    async def protein_families(self, household_id: str) -> dict[UUID, UUID]:
        result = await self._session.execute(
            select(Ingredient.id, Ingredient.protein_family_id).where(
                Ingredient.household_id == household_id,
                Ingredient.is_protein.is_(True),
                Ingredient.protein_family_id.is_not(None),
            )
        )
        return {ingredient_id: family_id for ingredient_id, family_id in result}

    async def create(self, household_id: str, fields: IngredientFields) -> StoredIngredient:
        stmt = insert(Ingredient).values(household_id=household_id, **asdict(fields)).returning(*_COLUMNS)
        return _stored(await self._save(stmt))

    async def update(self, household_id: str, ingredient_id: UUID, fields: IngredientFields) -> StoredIngredient | None:
        stmt = (
            update(Ingredient)
            .where(Ingredient.id == ingredient_id, Ingredient.household_id == household_id)
            .values(**asdict(fields), updated_at=func.now())
            .returning(*_COLUMNS)
        )
        row = await self._save(stmt)
        return None if row is None else _stored(row)

    async def get_locked(self, household_id: str, ingredient_id: UUID, *, for_change: bool) -> StoredIngredient | None:
        stmt = select(*_COLUMNS).where(Ingredient.id == ingredient_id, Ingredient.household_id == household_id)
        stmt = stmt.with_for_update(read=not for_change)
        row = (await self._session.execute(stmt)).one_or_none()
        return None if row is None else _stored(row)

    async def delete(self, household_id: str, ingredient_id: UUID) -> bool:
        # The foreign keys decide whether the ingredient is in use, so a pack, recipe line or side saved at the same
        # moment still gives InUseError rather than a 500. The savepoint keeps the request's transaction usable for the
        # 409's detail.
        stmt = (
            delete(Ingredient)
            .where(Ingredient.id == ingredient_id, Ingredient.household_id == household_id)
            .returning(Ingredient.id)
        )
        try:
            async with self._session.begin_nested():
                row = (await self._session.execute(stmt)).one_or_none()
        except IntegrityError as exc:
            if any(is_violation(exc, FOREIGN_KEY_VIOLATION, key) for key in USED_BY_KEYS):
                raise InUseError from exc
            raise
        return row is not None

    async def _save(self, stmt: Executable) -> Row | None:
        """Run an insert or update. A clash on the name is DuplicateNameError, and a missing family is
        UnknownProteinFamilyError: the service checks the family first, so that covers one deleted in between.
        """
        try:
            return await execute_unique(self._session, stmt, NAME_INDEX)
        except IntegrityError as exc:
            if is_violation(exc, FOREIGN_KEY_VIOLATION, INGREDIENT_FAMILY_KEY):
                raise UnknownProteinFamilyError from exc
            raise
