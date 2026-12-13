"""Plan repository — concrete implementation (014-plans, 016-plan-day-sides, 017, 019-events)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import and_, case, delete, exists, false, func, insert, or_, select, text, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    FreezerMeal,
    FreezerPackDeduction,
    Household,
    Ingredient,
    Plan,
    PlanDay,
    PlanDayFreezerMeal,
    ProteinFamily,
    Recipe,
    RecipeSide,
)
from app.repositories.protocols import (
    EventMeal,
    IngredientSideFields,
    LimitedTimeReason,
    PlanDayFields,
    PlanDinnerFields,
    PreferredSideFields,
    ProteinFamilyGapReason,
    ProteinGapReason,
    RecipeGapReason,
    RecipeSideFields,
    SlotReason,
    SpecialReason,
    StoredPlan,
    WeekdayTimeReason,
)

DRAFT = "draft"
ACTIVE = "active"

_PLAN_COLUMNS = (Plan.id, Plan.status, Plan.first_day, Plan.last_day, Plan.keep_later_dinners)


def _reason_json(reason: SlotReason) -> dict[str, Any]:
    """A reason as stored in plan_days.no_suitable_reasons: the API's SlotRule (017)."""
    match reason:
        case LimitedTimeReason(max_minutes=minutes):
            return {"rule": "limitedTime", "maxMinutes": minutes}
        case WeekdayTimeReason(max_minutes=minutes):
            return {"rule": "weekdayTime", "maxMinutes": minutes}
        case SpecialReason(tag=tag):
            return {"rule": "special", "tag": tag}
        case ProteinGapReason(ingredient_ids=ids):
            return {"rule": "proteinGap", "ingredientIds": [str(i) for i in ids]}
        case ProteinFamilyGapReason(protein_family_ids=ids):
            return {"rule": "proteinFamilyGap", "proteinFamilyIds": [str(i) for i in ids]}
        case RecipeGapReason():
            return {"rule": "recipeGap"}


def _reason(stored: dict[str, Any]) -> SlotReason:
    match stored["rule"]:
        case "limitedTime":
            return LimitedTimeReason(max_minutes=stored["maxMinutes"])
        case "weekdayTime":
            return WeekdayTimeReason(max_minutes=stored["maxMinutes"])
        case "special":
            return SpecialReason(tag=stored["tag"])
        case "proteinGap":
            return ProteinGapReason(ingredient_ids=tuple(UUID(i) for i in stored["ingredientIds"]))
        case "proteinFamilyGap":
            return ProteinFamilyGapReason(protein_family_ids=tuple(UUID(i) for i in stored["proteinFamilyIds"]))
        case "recipeGap":
            return RecipeGapReason()
    raise ValueError(f"Unknown stored slot rule {stored['rule']!r}.")


def _without_deleted(
    reasons: tuple[SlotReason, ...], ingredients: set[UUID], families: set[UUID]
) -> tuple[SlotReason, ...]:
    """The reasons without the ingredients and families that are gone, and without a gap that has none left."""
    kept: list[SlotReason] = []
    for reason in reasons:
        match reason:
            case ProteinGapReason(ingredient_ids=ids):
                ids = tuple(i for i in ids if i in ingredients)
                if ids:
                    kept.append(ProteinGapReason(ingredient_ids=ids))
            case ProteinFamilyGapReason(protein_family_ids=ids):
                ids = tuple(i for i in ids if i in families)
                if ids:
                    kept.append(ProteinFamilyGapReason(protein_family_ids=ids))
            case _:
                kept.append(reason)
    return tuple(kept)


def _side_values(side: PreferredSideFields | None) -> dict:
    match side:
        case IngredientSideFields(ingredient_id=ingredient_id):
            return {"side_ingredient_id": ingredient_id, "side_recipe_id": None}
        case RecipeSideFields(recipe_id=recipe_id):
            return {"side_ingredient_id": None, "side_recipe_id": recipe_id}
        case None:
            return {"side_ingredient_id": None, "side_recipe_id": None}


def _side(ingredient_id: UUID | None, recipe_id: UUID | None) -> PreferredSideFields | None:
    if ingredient_id is not None:
        return IngredientSideFields(ingredient_id=ingredient_id)
    if recipe_id is not None:
        return RecipeSideFields(recipe_id=recipe_id)
    return None


def shown_side(column, side_column):
    """The day's stored side in `column`, or null when it isn't one of the dinner's recipe's sides any longer.

    Worked out when read (016-plan-day-sides): taking a side off a recipe, deleting a side recipe or making it a main
    never has to touch the plan days.
    """
    still_a_side = exists().where(
        RecipeSide.household_id == PlanDay.household_id,
        RecipeSide.recipe_id == PlanDay.recipe_id,
        side_column == column,
    )
    return case((still_a_side, column), else_=None)


def _row(plan_id: UUID, household_id: str, day: PlanDayFields) -> dict:
    """A plan_days row. A leftovers day from an earlier day stores only its own servings."""
    return {
        "plan_id": plan_id,
        "household_id": household_id,
        "day": day.day,
        "recipe_id": day.dinner.recipe_id if day.dinner else None,
        "recipe_name": day.dinner.recipe_name if day.dinner else None,
        "servings": day.dinner.servings if day.dinner else day.leftovers_servings,
        **_side_values(day.dinner.side if day.dinner else None),
        "no_suitable_reasons": None
        if day.no_suitable_option is None
        else [_reason_json(reason) for reason in day.no_suitable_option],
        "emptied_by_hand": day.emptied_by_hand,
        "leftovers_of": day.leftovers_of,
        "extra_freezer_servings": day.dinner.extra_freezer_servings if day.dinner else None,
    }


def _meal_rows(plan_id: UUID, household_id: str, days: Sequence[PlanDayFields]) -> list[dict]:
    """The reservations of the days' ready-made meals (027-planner-freezer-days)."""
    return [
        {
            "plan_id": plan_id,
            "household_id": household_id,
            "day": day.day,
            "position": position,
            "freezer_meal_id": meal.id,
        }
        for day in days
        for position, meal in enumerate(day.meals)
    ]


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
        # A draft whose last day has passed can't be seen or confirmed any more, so the meals its days reserve are free.
        stale = select(Plan.id).where(
            Plan.household_id == household_id,
            Plan.status == DRAFT,
            Plan.last_day < text("(now() AT TIME ZONE 'Europe/Stockholm')::date"),
        )
        await self._session.execute(
            delete(PlanDayFreezerMeal).where(
                PlanDayFreezerMeal.household_id == household_id, PlanDayFreezerMeal.plan_id.in_(stale)
            )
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
        self,
        household_id: str,
        first_day: date,
        last_day: date,
        days: Sequence[PlanDayFields],
        keep_later_dinners: bool = True,
    ) -> StoredPlan:
        await self._session.execute(delete(Plan).where(Plan.household_id == household_id, Plan.status == DRAFT))
        plan_id = await self._session.scalar(
            insert(Plan)
            .values(
                household_id=household_id,
                status=DRAFT,
                first_day=first_day,
                last_day=last_day,
                keep_later_dinners=keep_later_dinners,
            )
            .returning(Plan.id)
        )
        await self._session.execute(insert(PlanDay), [_row(plan_id, household_id, day) for day in days])
        if meals := _meal_rows(plan_id, household_id, days):
            await self._session.execute(insert(PlanDayFreezerMeal), meals)
        return StoredPlan(
            id=plan_id,
            status=DRAFT,
            first_day=first_day,
            last_day=last_day,
            days=tuple(days),
            keep_later_dinners=keep_later_dinners,
        )

    async def merge_draft(
        self,
        household_id: str,
        active_id: UUID,
        draft_id: UUID,
        *,
        start: date,
        drop_through: date | None,
        gaps: Sequence[PlanDayFields],
        first_day: date,
        last_day: date,
    ) -> StoredPlan:
        # The draft's rows move to the active plan by their plan_id, so no recipe or side foreign key is checked
        # again, and a recipe released meanwhile stays released. The active plan's days in the draft's period are
        # deleted first, so the moved days never meet them.
        in_active = [PlanDay.household_id == household_id, PlanDay.plan_id == active_id, PlanDay.day >= start]
        if drop_through is not None:
            in_active.append(PlanDay.day <= drop_through)
        await self._session.execute(delete(PlanDay).where(*in_active))
        # The meals the replaced or deleted days reserved are free, and the draft's move with their days. The draft's
        # reservations of days before `start` go with the draft.
        reserved_days = [PlanDayFreezerMeal.household_id == household_id, PlanDayFreezerMeal.day >= start]
        if drop_through is not None:
            reserved_days_in_active = [*reserved_days, PlanDayFreezerMeal.day <= drop_through]
        else:
            reserved_days_in_active = reserved_days
        await self._session.execute(
            delete(PlanDayFreezerMeal).where(PlanDayFreezerMeal.plan_id == active_id, *reserved_days_in_active)
        )
        await self._session.execute(
            update(PlanDayFreezerMeal)
            .where(PlanDayFreezerMeal.plan_id == draft_id, *reserved_days)
            .values(plan_id=active_id)
        )
        await self._session.execute(
            update(PlanDay)
            .where(PlanDay.household_id == household_id, PlanDay.plan_id == draft_id, PlanDay.day >= start)
            .values(plan_id=active_id)
        )
        if gaps:
            await self._session.execute(insert(PlanDay), [_row(active_id, household_id, day) for day in gaps])
        await self._session.execute(delete(Plan).where(Plan.id == draft_id, Plan.household_id == household_id))
        await self._session.execute(
            update(Plan)
            .where(Plan.id == active_id, Plan.household_id == household_id)
            .values(first_day=first_day, last_day=last_day)
        )
        plan = await self.get(household_id, active_id)
        if plan is None:
            raise AssertionError("The active plan is gone, although the household's plans were locked.")
        return plan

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
        # The packs the emptied days held (as a main, or as a side recipe) are back (#20).
        held_days = select(PlanDay.plan_id, PlanDay.day).where(
            PlanDay.household_id == household_id,
            PlanDay.day >= today,
            or_(PlanDay.recipe_id == recipe_id, PlanDay.side_recipe_id == recipe_id),
        )
        await self._session.execute(
            delete(FreezerPackDeduction).where(
                FreezerPackDeduction.household_id == household_id,
                tuple_(FreezerPackDeduction.plan_id, FreezerPackDeduction.day).in_(held_days),
            )
        )
        await self._session.execute(
            update(PlanDay)
            .where(in_household, PlanDay.day >= today)
            .values(recipe_id=None, recipe_name=None, servings=None, extra_freezer_servings=None, **_side_values(None))
        )
        # The planned boxes of the emptied days go with them (#70), and with their reservations.
        await self._session.execute(
            delete(FreezerMeal).where(
                FreezerMeal.household_id == household_id,
                FreezerMeal.recipe_id == recipe_id,
                FreezerMeal.planned_from >= today,
            )
        )
        current_name = (
            select(Recipe.name).where(Recipe.id == recipe_id, Recipe.household_id == household_id).scalar_subquery()
        )
        await self._session.execute(update(PlanDay).where(in_household).values(recipe_name=current_name))

    async def set_side(self, household_id: str, plan_id: UUID, day: date, side: PreferredSideFields | None) -> None:
        await self._session.execute(
            update(PlanDay)
            .where(PlanDay.household_id == household_id, PlanDay.plan_id == plan_id, PlanDay.day == day)
            .values(**_side_values(side))
        )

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
        # A day written is written with exactly the meals it keeps: any it had before are free (#239).
        await self._session.execute(
            delete(PlanDayFreezerMeal).where(
                PlanDayFreezerMeal.household_id == household_id,
                PlanDayFreezerMeal.plan_id == plan_id,
                PlanDayFreezerMeal.day.in_([day.day for day in days]),
            )
        )
        if meals := _meal_rows(plan_id, household_id, days):
            await self._session.execute(insert(PlanDayFreezerMeal), meals)

    async def cooking_days_around(
        self, household_id: str, plan: StoredPlan, since: date, until: date
    ) -> list[tuple[date, UUID]]:
        # An active plan's days inside this plan's period are left out: when both have the day, this plan's counts. So
        # are its days after the period of a draft that deletes them when it is confirmed (keep_later_dinners).
        after = PlanDay.day > plan.last_day if plan.keep_later_dinners else false()
        outside = and_(Plan.status == ACTIVE, or_(PlanDay.day < plan.first_day, after))
        result = await self._session.execute(
            select(PlanDay.day, PlanDay.recipe_id)
            .join(Plan, and_(Plan.id == PlanDay.plan_id, Plan.household_id == PlanDay.household_id))
            .where(
                PlanDay.household_id == household_id,
                PlanDay.recipe_id.is_not(None),
                PlanDay.day >= since,
                PlanDay.day <= until,
                or_(PlanDay.plan_id == plan.id, outside),
            )
            .order_by(PlanDay.day, PlanDay.plan_id)
        )
        return [(day, recipe_id) for day, recipe_id in result]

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
                PlanDay.no_suitable_reasons,
                PlanDay.emptied_by_hand,
                PlanDay.leftovers_of,
                PlanDay.extra_freezer_servings,
                shown_side(PlanDay.side_ingredient_id, RecipeSide.ingredient_id).label("side_ingredient_id"),
                shown_side(PlanDay.side_recipe_id, RecipeSide.side_recipe_id).label("side_recipe_id"),
            )
            .outerjoin(Recipe, and_(Recipe.id == PlanDay.recipe_id, Recipe.household_id == PlanDay.household_id))
            .where(PlanDay.household_id == household_id, PlanDay.plan_id.in_([row.id for row in rows]))
            .order_by(PlanDay.plan_id, PlanDay.day)
        )
        days: dict[UUID, list[PlanDayFields]] = defaultdict(list)
        meals = await self._meals_of_days(household_id, [row.id for row in rows])
        for row in result:
            dinner = (
                None
                if row.recipe_name is None
                else PlanDinnerFields(
                    recipe_id=row.recipe_id,
                    recipe_name=row.recipe_name,
                    servings=row.servings,
                    side=_side(row.side_ingredient_id, row.side_recipe_id),
                    extra_freezer_servings=row.extra_freezer_servings,
                )
            )
            reasons = None if row.no_suitable_reasons is None else tuple(map(_reason, row.no_suitable_reasons))
            days[row.plan_id].append(
                PlanDayFields(
                    day=row.day,
                    dinner=dinner,
                    no_suitable_option=reasons,
                    # A leftovers day from an earlier day stores only its own servings (019-events).
                    leftovers_servings=row.servings if dinner is None else None,
                    emptied_by_hand=row.emptied_by_hand,
                    leftovers_of=row.leftovers_of,
                    meals=tuple(meals.get((row.plan_id, row.day), ())),
                )
            )
        await self._drop_deleted_from_reasons(household_id, days)
        return [
            StoredPlan(
                id=row.id,
                status=row.status,
                first_day=row.first_day,
                last_day=row.last_day,
                days=tuple(days[row.id]),
                keep_later_dinners=row.keep_later_dinners,
            )
            for row in rows
        ]

    async def _meals_of_days(
        self, household_id: str, plan_ids: Sequence[UUID]
    ) -> dict[tuple[UUID, date], list[EventMeal]]:
        """The ready-made meals the planner gave each day (plan and date) of these plans, in order."""
        result = await self._session.execute(
            select(
                PlanDayFreezerMeal.plan_id,
                PlanDayFreezerMeal.day,
                FreezerMeal.id,
                FreezerMeal.recipe_id,
                Recipe.name,
                FreezerMeal.servings,
            )
            .join(
                FreezerMeal,
                and_(
                    FreezerMeal.id == PlanDayFreezerMeal.freezer_meal_id,
                    FreezerMeal.household_id == PlanDayFreezerMeal.household_id,
                ),
            )
            .join(Recipe, and_(Recipe.id == FreezerMeal.recipe_id, Recipe.household_id == FreezerMeal.household_id))
            .where(PlanDayFreezerMeal.household_id == household_id, PlanDayFreezerMeal.plan_id.in_(list(plan_ids)))
            .order_by(PlanDayFreezerMeal.plan_id, PlanDayFreezerMeal.day, PlanDayFreezerMeal.position)
        )
        meals: dict[tuple[UUID, date], list[EventMeal]] = defaultdict(list)
        for plan_id, day, meal_id, recipe_id, recipe_name, servings in result:
            meals[(plan_id, day)].append(
                EventMeal(id=meal_id, recipe_id=recipe_id, recipe_name=recipe_name, servings=servings)
            )
        return meals

    async def _drop_deleted_from_reasons(self, household_id: str, days: dict[UUID, list[PlanDayFields]]) -> None:
        """Leave out of the gap reasons the ingredients and protein families the household has deleted since."""
        ingredient_ids: set[UUID] = set()
        family_ids: set[UUID] = set()
        for day in (day for plan_days in days.values() for day in plan_days):
            for reason in day.no_suitable_option or ():
                match reason:
                    case ProteinGapReason(ingredient_ids=ids):
                        ingredient_ids.update(ids)
                    case ProteinFamilyGapReason(protein_family_ids=ids):
                        family_ids.update(ids)
        if not ingredient_ids and not family_ids:
            return
        ingredients = set(
            await self._session.scalars(
                select(Ingredient.id).where(Ingredient.household_id == household_id, Ingredient.id.in_(ingredient_ids))
            )
        )
        families = set(
            await self._session.scalars(
                select(ProteinFamily.id).where(
                    ProteinFamily.household_id == household_id, ProteinFamily.id.in_(family_ids)
                )
            )
        )
        for plan_days in days.values():
            for index, day in enumerate(plan_days):
                if day.no_suitable_option:
                    reasons = _without_deleted(day.no_suitable_option, ingredients, families)
                    plan_days[index] = replace(day, no_suitable_option=reasons)
