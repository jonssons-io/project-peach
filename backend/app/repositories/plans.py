"""Plan repository — concrete implementation (014-plans, 017-events)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from datetime import date
from uuid import UUID

from sqlalchemy import and_, delete, func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Household, Plan, PlanDay, Recipe
from app.repositories.protocols import PlanDayFields, PlanDinnerFields, StoredPlan

DRAFT = "draft"
ACTIVE = "active"

_PLAN_COLUMNS = (Plan.id, Plan.status, Plan.first_day, Plan.last_day)


class PlanRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def today(self) -> date:
        return await self._session.scalar(text("SELECT (now() AT TIME ZONE 'Europe/Stockholm')::date"))

    async def lock_plans(self, household_id: str) -> None:
        # FOR NO KEY UPDATE serialises plan changes per household without blocking the FOR KEY SHARE locks that
        # every insert into another household table takes on this row through its foreign key.
        await self._session.execute(
            select(Household.id).where(Household.id == household_id).with_for_update(key_share=True)
        )

    async def get(self, household_id: str, plan_id: UUID) -> StoredPlan | None:
        rows = (
            await self._session.execute(
                select(*_PLAN_COLUMNS).where(Plan.id == plan_id, Plan.household_id == household_id)
            )
        ).all()
        plans = await self._with_days(household_id, rows)
        return plans[0] if plans else None

    async def find_current(self, household_id: str, status: str, today: date) -> StoredPlan | None:
        rows = (
            await self._session.execute(
                select(*_PLAN_COLUMNS)
                .where(Plan.household_id == household_id, Plan.status == status, Plan.last_day >= today)
                .order_by(Plan.first_day.desc(), Plan.created_at.desc())
                .limit(1)
            )
        ).all()
        plans = await self._with_days(household_id, rows)
        return plans[0] if plans else None

    async def last_planned(self, household_id: str, since: date, before: date) -> dict[UUID, date]:
        result = await self._session.execute(
            select(PlanDay.recipe_id, func.max(PlanDay.day))
            .join(Plan, and_(Plan.id == PlanDay.plan_id, Plan.household_id == PlanDay.household_id))
            .where(
                PlanDay.household_id == household_id,
                Plan.status == ACTIVE,
                PlanDay.recipe_id.is_not(None),
                PlanDay.day >= since,
                PlanDay.day < before,
            )
            .group_by(PlanDay.recipe_id)
        )
        return {recipe_id: day for recipe_id, day in result}

    async def replace_draft(
        self, household_id: str, first_day: date, last_day: date, days: Sequence[PlanDayFields]
    ) -> StoredPlan:
        await self._session.execute(delete(Plan).where(Plan.household_id == household_id, Plan.status == DRAFT))
        plan_id = await self._session.scalar(
            insert(Plan)
            .values(household_id=household_id, status=DRAFT, first_day=first_day, last_day=last_day)
            .returning(Plan.id)
        )
        await self._session.execute(insert(PlanDay), [_row(plan_id, household_id, day) for day in days])
        return StoredPlan(id=plan_id, status=DRAFT, first_day=first_day, last_day=last_day, days=tuple(days))

    async def activate(self, household_id: str, plan_id: UUID) -> StoredPlan:
        await self._session.execute(
            update(Plan)
            .where(Plan.id == plan_id, Plan.household_id == household_id, Plan.status == DRAFT)
            .values(status=ACTIVE, confirmed_at=func.now())
        )
        plan = await self.get(household_id, plan_id)
        if plan is None:
            raise AssertionError("The plan to activate is gone, although the household's plans were locked.")
        return plan

    async def delete(self, household_id: str, plan_id: UUID) -> bool:
        # The plan's days go with it (ON DELETE CASCADE).
        result = await self._session.execute(
            delete(Plan).where(Plan.id == plan_id, Plan.household_id == household_id).returning(Plan.id)
        )
        return result.one_or_none() is not None

    async def release_recipe(self, household_id: str, recipe_id: UUID, today: date) -> None:
        in_household = and_(PlanDay.household_id == household_id, PlanDay.recipe_id == recipe_id)
        await self._session.execute(
            update(PlanDay)
            .where(in_household, PlanDay.day >= today)
            .values(recipe_id=None, recipe_name=None, servings=None)
        )
        current_name = (
            select(Recipe.name).where(Recipe.id == recipe_id, Recipe.household_id == household_id).scalar_subquery()
        )
        await self._session.execute(update(PlanDay).where(in_household).values(recipe_name=current_name))

    async def save_days(self, household_id: str, plan_id: UUID, days: Sequence[PlanDayFields]) -> None:
        if not days:
            return
        await self._session.execute(
            delete(PlanDay).where(
                PlanDay.household_id == household_id,
                PlanDay.plan_id == plan_id,
                PlanDay.day.in_([day.day for day in days]),
            )
        )
        await self._session.execute(insert(PlanDay), [_row(plan_id, household_id, day) for day in days])

    async def _with_days(self, household_id: str, rows: Sequence) -> list[StoredPlan]:
        if not rows:
            return []
        result = await self._session.execute(
            select(
                PlanDay.plan_id,
                PlanDay.day,
                PlanDay.recipe_id,
                func.coalesce(Recipe.name, PlanDay.recipe_name).label("recipe_name"),
                PlanDay.servings,
            )
            .outerjoin(Recipe, and_(Recipe.id == PlanDay.recipe_id, Recipe.household_id == PlanDay.household_id))
            .where(PlanDay.household_id == household_id, PlanDay.plan_id.in_([row.id for row in rows]))
            .order_by(PlanDay.plan_id, PlanDay.day)
        )
        days: dict[UUID, list[PlanDayFields]] = defaultdict(list)
        for row in result:
            if row.recipe_name is None:
                days[row.plan_id].append(PlanDayFields(day=row.day, dinner=None, leftovers_servings=row.servings))
            else:
                dinner = PlanDinnerFields(recipe_id=row.recipe_id, recipe_name=row.recipe_name, servings=row.servings)
                days[row.plan_id].append(PlanDayFields(day=row.day, dinner=dinner))
        return [
            StoredPlan(
                id=row.id, status=row.status, first_day=row.first_day, last_day=row.last_day, days=tuple(days[row.id])
            )
            for row in rows
        ]


def _row(plan_id: UUID, household_id: str, day: PlanDayFields) -> dict:
    """A plan_days row. A leftovers day from an earlier day stores only its own servings."""
    return {
        "plan_id": plan_id,
        "household_id": household_id,
        "day": day.day,
        "recipe_id": day.dinner.recipe_id if day.dinner else None,
        "recipe_name": day.dinner.recipe_name if day.dinner else None,
        "servings": day.dinner.servings if day.dinner else day.leftovers_servings,
    }
