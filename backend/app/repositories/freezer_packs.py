"""Freezer pack repository — concrete implementation."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import asdict
from datetime import date
from uuid import UUID

from sqlalchemy import and_, delete, exists, func, insert, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Event,
    EventFreezerMeal,
    FreezerMeal,
    FreezerPack,
    FreezerPackDeduction,
    Ingredient,
    Plan,
    PlanDayFreezerMeal,
)
from app.repositories.names import SORT_COLLATION
from app.repositories.protocols import (
    CONFIRMED_STATUSES,
    FreezerPackFields,
    PackTooBigError,
    StoredDeduction,
    StoredFreezerPack,
)

# The packs' foreign key to their ingredient (008-freezer-packs). Deleting an ingredient that has packs breaks it.
PACK_INGREDIENT_KEY = "freezer_packs_ingredient_fkey"

# The CHECK on freezer_packs.size (008-freezer-packs).
MAX_PACK_SIZE = 100000

_COLUMNS = (FreezerPack.id, FreezerPack.ingredient_id, FreezerPack.size, FreezerPack.added_on, FreezerPack.counted)


def _taken():
    """What the active plan's days have deducted of the pack."""
    return (
        select(func.coalesce(func.sum(FreezerPackDeduction.amount), 0))
        .where(
            FreezerPackDeduction.pack_id == FreezerPack.id,
            FreezerPackDeduction.household_id == FreezerPack.household_id,
        )
        .scalar_subquery()
    )


def _stored(row) -> StoredFreezerPack:
    return StoredFreezerPack(
        id=row.id,
        ingredient_id=row.ingredient_id,
        size=row.size,
        added_on=row.added_on,
        taken=getattr(row, "taken", 0),
        counted=row.counted,
    )


class FreezerPackRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_for_household(self, household_id: str) -> list[StoredFreezerPack]:
        result = await self._session.execute(
            select(*_COLUMNS, _taken().label("taken"))
            .join(
                Ingredient,
                and_(Ingredient.id == FreezerPack.ingredient_id, Ingredient.household_id == FreezerPack.household_id),
            )
            .where(FreezerPack.household_id == household_id)
            .order_by(
                Ingredient.name.collate(SORT_COLLATION),
                Ingredient.id,
                FreezerPack.added_on,
                FreezerPack.created_at,
                FreezerPack.id,
            )
        )
        return [_stored(row) for row in result]

    async def count_for_ingredient(self, household_id: str, ingredient_id: UUID) -> int:
        return await self._session.scalar(
            select(func.count())
            .select_from(FreezerPack)
            .where(FreezerPack.household_id == household_id, FreezerPack.ingredient_id == ingredient_id)
        )

    async def protein_totals(self, household_id: str) -> dict[UUID, int]:
        result = await self._session.execute(
            select(FreezerPack.ingredient_id, func.sum(FreezerPack.size - _taken()))
            .join(
                Ingredient,
                and_(Ingredient.id == FreezerPack.ingredient_id, Ingredient.household_id == FreezerPack.household_id),
            )
            .where(FreezerPack.household_id == household_id, Ingredient.is_protein)
            .group_by(FreezerPack.ingredient_id)
        )
        return {ingredient_id: int(total) for ingredient_id, total in result if total > 0}

    async def lock_all(self, household_id: str) -> list[StoredFreezerPack]:
        await self._session.execute(
            select(FreezerPack.id)
            .where(FreezerPack.household_id == household_id)
            .order_by(FreezerPack.id)
            .with_for_update()
        )
        return await self.list_for_household(household_id)

    async def deductions(self, household_id: str) -> list[StoredDeduction]:
        result = await self._session.execute(
            select(
                FreezerPackDeduction.plan_id,
                FreezerPackDeduction.day,
                FreezerPackDeduction.pack_id,
                FreezerPackDeduction.amount,
                FreezerPackDeduction.signature,
            )
            .where(FreezerPackDeduction.household_id == household_id)
            .order_by(FreezerPackDeduction.day, FreezerPackDeduction.plan_id, FreezerPackDeduction.pack_id)
        )
        return [StoredDeduction(*row) for row in result]

    async def write_deductions(
        self, household_id: str, remove: Collection[tuple[UUID, date]], add: Sequence[StoredDeduction]
    ) -> None:
        if remove:
            await self._session.execute(
                delete(FreezerPackDeduction).where(
                    FreezerPackDeduction.household_id == household_id,
                    tuple_(FreezerPackDeduction.plan_id, FreezerPackDeduction.day).in_(list(remove)),
                )
            )
        if add:
            # A day topped up on a pack it already holds some of takes the difference on top.
            stmt = pg_insert(FreezerPackDeduction).values(
                [{"household_id": household_id, **asdict(row)} for row in add]
            )
            await self._session.execute(
                stmt.on_conflict_do_update(
                    index_elements=["plan_id", "day", "pack_id"],
                    set_={"amount": FreezerPackDeduction.amount + stmt.excluded.amount},
                )
            )

    async def settle_past(self, household_id: str, today: date) -> None:
        past = FreezerPackDeduction.day < today
        eaten = (
            select(FreezerPackDeduction.pack_id, func.sum(FreezerPackDeduction.amount).label("amount"))
            .where(FreezerPackDeduction.household_id == household_id, past)
            .group_by(FreezerPackDeduction.pack_id)
        )
        sizes = {
            pack_id: size
            for pack_id, size in await self._session.execute(
                select(FreezerPack.id, FreezerPack.size).where(FreezerPack.household_id == household_id)
            )
        }
        for pack_id, amount in (await self._session.execute(eaten)).all():
            # Whatever other days hold of the pack is still in its rows, so it is used up only with no rows left.
            if amount >= sizes[pack_id]:
                await self._session.execute(
                    delete(FreezerPack).where(FreezerPack.id == pack_id, FreezerPack.household_id == household_id)
                )
            else:
                await self._session.execute(
                    update(FreezerPack)
                    .where(FreezerPack.id == pack_id, FreezerPack.household_id == household_id)
                    .values(
                        size=FreezerPack.size - amount,
                        # What was eaten is gone from what was counted too, so a pack filled up again counts anew.
                        counted=func.greatest(FreezerPack.counted - amount, 0),
                        updated_at=func.now(),
                    )
                )
        await self._session.execute(
            delete(FreezerPackDeduction).where(FreezerPackDeduction.household_id == household_id, past)
        )

    async def set_counted(self, household_id: str, sizes: Mapping[UUID, int]) -> None:
        for pack_id, size in sizes.items():
            await self._session.execute(
                update(FreezerPack)
                .where(FreezerPack.household_id == household_id, FreezerPack.id == pack_id)
                .values(counted=size)
            )

    async def households_to_settle(self, today: date) -> list[str]:
        has_rows = select(FreezerPackDeduction.household_id)
        has_current_plan = (
            select(Plan.household_id)
            .where(Plan.status.in_(CONFIRMED_STATUSES), Plan.last_day >= today)
            .where(exists().where(FreezerPack.household_id == Plan.household_id))
        )
        planned_past = select(FreezerMeal.household_id).where(FreezerMeal.planned_from < today)
        eaten_by_event = (
            select(EventFreezerMeal.household_id)
            .join(
                Event, and_(Event.id == EventFreezerMeal.event_id, Event.household_id == EventFreezerMeal.household_id)
            )
            .join(
                FreezerMeal,
                and_(FreezerMeal.id == EventFreezerMeal.freezer_meal_id, FreezerMeal.eaten_on.is_(None)),
            )
            .where(Event.day < today)
        )
        eaten_by_day = (
            select(PlanDayFreezerMeal.household_id)
            .join(
                Plan,
                and_(Plan.id == PlanDayFreezerMeal.plan_id, Plan.household_id == PlanDayFreezerMeal.household_id),
            )
            .join(
                FreezerMeal,
                and_(FreezerMeal.id == PlanDayFreezerMeal.freezer_meal_id, FreezerMeal.eaten_on.is_(None)),
            )
            .where(PlanDayFreezerMeal.day < today, Plan.status.in_(CONFIRMED_STATUSES))
        )
        union = has_rows.union(has_current_plan, planned_past, eaten_by_event, eaten_by_day).subquery()
        return list(await self._session.scalars(select(union.c.household_id)))

    async def create(self, household_id: str, fields: FreezerPackFields) -> StoredFreezerPack:
        stmt = insert(FreezerPack).values(household_id=household_id, **asdict(fields)).returning(*_COLUMNS)
        return _stored((await self._session.execute(stmt)).one())

    async def update(self, household_id: str, pack_id: UUID, fields: FreezerPackFields) -> StoredFreezerPack | None:
        # The size given is what is left, so what the active plan took stays on top of it. Locked first, so a settle
        # can't add rows between reading them and the save. Another ingredient can't keep the rows.
        current = (
            await self._session.execute(
                select(FreezerPack.ingredient_id, _taken().label("taken"))
                .where(FreezerPack.id == pack_id, FreezerPack.household_id == household_id)
                .with_for_update()
            )
        ).one_or_none()
        if current is None:
            return None
        taken = current.taken
        if current.ingredient_id != fields.ingredient_id and taken:
            await self._release_days_of(household_id, pack_id)
            taken = 0
        if fields.size + taken > MAX_PACK_SIZE:
            raise PackTooBigError
        stmt = (
            update(FreezerPack)
            .where(FreezerPack.id == pack_id, FreezerPack.household_id == household_id)
            .values(
                ingredient_id=fields.ingredient_id,
                size=fields.size + taken,
                # A pack of another ingredient is a new pack to the shopping lists.
                counted=FreezerPack.counted if current.ingredient_id == fields.ingredient_id else 0,
                updated_at=func.now(),
            )
            .returning(*_COLUMNS)
        )
        row = (await self._session.execute(stmt)).one()
        return StoredFreezerPack(
            id=row.id,
            ingredient_id=row.ingredient_id,
            size=row.size,
            added_on=row.added_on,
            taken=taken,
            counted=row.counted,
        )

    async def _lock(self, household_id: str, pack_id: UUID) -> bool:
        """Lock the pack FOR UPDATE before touching its rows, as a settle locks the packs before it writes rows."""
        found = await self._session.scalar(
            select(FreezerPack.id)
            .where(FreezerPack.id == pack_id, FreezerPack.household_id == household_id)
            .with_for_update()
        )
        return found is not None

    async def _release_days_of(self, household_id: str, pack_id: UUID) -> None:
        """Delete the rows of every day that holds the pack, all its packs: the day takes its packs anew."""
        days = select(FreezerPackDeduction.plan_id, FreezerPackDeduction.day).where(
            FreezerPackDeduction.pack_id == pack_id, FreezerPackDeduction.household_id == household_id
        )
        await self._session.execute(
            delete(FreezerPackDeduction).where(
                FreezerPackDeduction.household_id == household_id,
                tuple_(FreezerPackDeduction.plan_id, FreezerPackDeduction.day).in_(days),
            )
        )

    async def delete(self, household_id: str, pack_id: UUID) -> bool:
        if not await self._lock(household_id, pack_id):
            return False
        # The days that hold it take other stock at the next settle, all their packs anew.
        await self._release_days_of(household_id, pack_id)
        result = await self._session.execute(
            delete(FreezerPack)
            .where(FreezerPack.id == pack_id, FreezerPack.household_id == household_id)
            .returning(FreezerPack.id)
        )
        return result.one_or_none() is not None
