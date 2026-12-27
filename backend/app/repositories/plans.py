"""Plan repository — concrete implementation (014-plans, 016-plan-day-sides, 017, 019-events,
036-several-sides,
037-leftovers-per-side)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, Select, and_, delete, false, func, insert, or_, select, text, tuple_, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    FreezerMeal,
    FreezerPackDeduction,
    Household,
    Ingredient,
    Plan,
    PlanDay,
    PlanDayFreezerMeal,
    PlanDaySide,
    ProteinFamily,
    Recipe,
    RecipeSide,
)
from app.repositories.protocols import (
    CONFIRMED_STATUSES,
    DaySide,
    EventMeal,
    LimitedTimeReason,
    NoCookingReason,
    PlanDayFields,
    PlanDinnerFields,
    PreferredSideFields,
    ProteinFamilyGapReason,
    ProteinGapReason,
    RecipeGapReason,
    SlotReason,
    SpecialReason,
    StoredPlan,
    WeekdayTimeReason,
)
from app.repositories.recipes import side_columns, side_of

DRAFT = "draft"
ACTIVE = "active"
# A household's hand-added days (#135): one extra plan with a row only for each day that has a dinner.
HAND = "hand"

_PLAN_COLUMNS = (
    Plan.id,
    Plan.status,
    Plan.first_day,
    Plan.last_day,
    Plan.keep_later_dinners,
    Plan.keep_hand_added_dinners,
)


def _reason_json(reason: SlotReason) -> dict[str, Any]:
    """A reason as stored in plan_days.no_suitable_reasons: the API's SlotRule (017)."""
    match reason:
        case LimitedTimeReason(max_minutes=minutes):
            return {"rule": "limitedTime", "maxMinutes": minutes}
        case WeekdayTimeReason(max_minutes=minutes):
            return {"rule": "weekdayTime", "maxMinutes": minutes}
        case NoCookingReason():
            return {"rule": "noCooking"}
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
        case "noCooking":
            return NoCookingReason()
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


def shown_sides(plan_ids) -> Select:
    """The sides of the plans' days, each day's in the order it is shown: the always served ones first, then the
    varied, each in the recipe's order. `plan_ids` is what plan_id is in. The recipe is the one the day cooks, or the
    one a leftovers day's or a freezer day's sides were picked for (037-leftovers-per-side).

    A stored side that isn't one of that recipe's sides any longer is left out. That is worked out here, when read
    (016-plan-day-sides), so taking a side off a recipe or making a side recipe a main never touches the days.
    """
    return (
        select(
            PlanDaySide.plan_id,
            PlanDaySide.day,
            PlanDaySide.ingredient_id,
            PlanDaySide.side_recipe_id,
            PlanDaySide.leftovers,
        )
        .join(
            PlanDay,
            and_(
                PlanDay.plan_id == PlanDaySide.plan_id,
                PlanDay.day == PlanDaySide.day,
                PlanDay.household_id == PlanDaySide.household_id,
            ),
        )
        .join(
            RecipeSide,
            and_(
                RecipeSide.household_id == PlanDay.household_id,
                RecipeSide.recipe_id == func.coalesce(PlanDay.recipe_id, PlanDay.sides_recipe_id),
                or_(
                    RecipeSide.ingredient_id == PlanDaySide.ingredient_id,
                    RecipeSide.side_recipe_id == PlanDaySide.side_recipe_id,
                ),
            ),
        )
        .where(PlanDaySide.plan_id.in_(plan_ids))
        .order_by(PlanDaySide.plan_id, PlanDaySide.day, RecipeSide.always.desc(), RecipeSide.position)
    )


def _row(plan_id: UUID, household_id: str, day: PlanDayFields) -> dict:
    """A plan_days row. A leftovers day from an earlier day stores only its own servings."""
    return {
        "plan_id": plan_id,
        "household_id": household_id,
        "day": day.day,
        "recipe_id": day.dinner.recipe_id if day.dinner else None,
        "recipe_name": day.dinner.recipe_name if day.dinner else None,
        "servings": day.dinner.servings if day.dinner else day.leftovers_servings,
        "no_suitable_reasons": None
        if day.no_suitable_option is None
        else [_reason_json(reason) for reason in day.no_suitable_option],
        "emptied_by_hand": day.emptied_by_hand,
        "from_hand": day.from_hand,
        "copy_edited": day.copy_edited,
        "leftovers_of": day.leftovers_of,
        "extra_freezer_servings": day.dinner.extra_freezer_servings if day.dinner else None,
        "sides_recipe_id": None if day.dinner else day.sides_recipe_id,
        "sides_for_freezer": day.dinner is not None and day.dinner.sides_for_freezer,
    }


def _side_rows(plan_id: UUID, household_id: str, days: Sequence[PlanDayFields]) -> list[dict]:
    """The sides of the days: of their dinners (036-several-sides), and of the leftovers days and freezer days
    (037-leftovers-per-side)."""
    return [
        {
            "plan_id": plan_id,
            "household_id": household_id,
            "day": day.day,
            "leftovers": side.leftovers,
            **side_columns(side.side),
        }
        for day in days
        for side in (day.sides if day.dinner is None else map(DaySide, day.dinner.sides))
    ]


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

    async def now(self) -> datetime:
        return await self._session.scalar(select(func.now()))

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
        # The hand-added days are no plan the API knows by id: they come through `get_hand` and the day-level
        # operations only.
        rows = (
            await self._session.execute(
                select(*_PLAN_COLUMNS).where(Plan.id == plan_id, Plan.household_id == household_id, Plan.status != HAND)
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

    async def get_hand(self, household_id: str) -> StoredPlan | None:
        rows = (
            await self._session.execute(
                select(*_PLAN_COLUMNS).where(Plan.household_id == household_id, Plan.status == HAND)
            )
        ).all()
        plans = await self._with_days(household_id, rows)
        return plans[0] if plans else None

    async def planned_days_between(self, household_id: str, since: date, until: date) -> list[StoredPlan]:
        # Every confirmed plan with a day in the range, the expired ones too, and the hand-added days, each read
        # whole.
        rows = (
            await self._session.execute(
                select(*_PLAN_COLUMNS)
                .where(
                    Plan.household_id == household_id,
                    Plan.status.in_(CONFIRMED_STATUSES),
                    Plan.last_day >= since,
                    Plan.first_day <= until,
                )
                .order_by(Plan.first_day, Plan.created_at)
            )
        ).all()
        return await self._with_days(household_id, rows)

    async def last_planned(self, household_id: str, since: date, before: date) -> dict[UUID, date]:
        result = await self._session.execute(
            select(PlanDay.recipe_id, func.max(PlanDay.day))
            .join(Plan, and_(Plan.id == PlanDay.plan_id, Plan.household_id == PlanDay.household_id))
            .where(
                PlanDay.household_id == household_id,
                Plan.status.in_(CONFIRMED_STATUSES),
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
        keep_hand_added_dinners: bool = True,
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
                keep_hand_added_dinners=keep_hand_added_dinners,
            )
            .returning(Plan.id)
        )
        await self._session.execute(insert(PlanDay), [_row(plan_id, household_id, day) for day in days])
        if sides := _side_rows(plan_id, household_id, days):
            await self._session.execute(insert(PlanDaySide), sides)
        if meals := _meal_rows(plan_id, household_id, days):
            await self._session.execute(insert(PlanDayFreezerMeal), meals)
        return StoredPlan(
            id=plan_id,
            status=DRAFT,
            first_day=first_day,
            last_day=last_day,
            days=tuple(days),
            keep_later_dinners=keep_later_dinners,
            keep_hand_added_dinners=keep_hand_added_dinners,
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
        # The draft's rows move to the active plan by their plan_id, and their sides follow (ON UPDATE CASCADE), so no
        # recipe foreign key is checked again, and a recipe released meanwhile stays released.
        # The active plan's days in the draft's period are deleted first, so the moved days never meet them.
        await self._settle_hand_days(household_id, draft_id, start)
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
        # The hand-added days the merged plan now spans, in a gap, become its days: they move into it, and no empty
        # gap day is added for their date.
        hand = select(Plan.id).where(Plan.household_id == household_id, Plan.status == HAND).scalar_subquery()
        await self._session.execute(
            update(PlanDay)
            .where(
                PlanDay.household_id == household_id,
                PlanDay.plan_id == hand,
                PlanDay.day >= first_day,
                PlanDay.day <= last_day,
            )
            .values(plan_id=active_id)
        )
        await self._trim_hand(household_id)
        if gaps:
            taken = set(
                await self._session.scalars(
                    select(PlanDay.day).where(PlanDay.plan_id == active_id, PlanDay.household_id == household_id)
                )
            )
            if free := [day for day in gaps if day.day not in taken]:
                await self._session.execute(insert(PlanDay), [_row(active_id, household_id, day) for day in free])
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

    async def activate(self, household_id: str, plan_id: UUID, today: date) -> StoredPlan:
        first_day = await self._session.scalar(
            select(Plan.first_day).where(Plan.id == plan_id, Plan.household_id == household_id)
        )
        await self._settle_hand_days(household_id, plan_id, max(first_day, today))
        await self._session.execute(
            update(Plan)
            .where(Plan.id == plan_id, Plan.household_id == household_id, Plan.status == DRAFT)
            .values(status=ACTIVE, confirmed_at=func.now())
        )
        plan = await self.get(household_id, plan_id)
        if plan is None:
            raise AssertionError("The plan to activate is gone, although the household's plans were locked.")
        return plan

    async def _settle_hand_days(self, household_id: str, draft_id: UUID, start: date) -> None:
        """What confirming a draft does with the hand-added days in its period from `start` on, before its days move
        (#135). Kept (`keep_hand_added_dinners`): a hand-added day still there moves into the draft and replaces the
        draft's day on its date; a draft day copied from a hand-added day that is gone since becomes an empty day.
        Replaced: the hand-added days are deleted. Either way the draft's copy marks are cleared and the hand plan's
        period is trimmed."""
        draft = (
            await self._session.execute(
                select(Plan.last_day, Plan.keep_hand_added_dinners).where(
                    Plan.id == draft_id, Plan.household_id == household_id
                )
            )
        ).one()
        hand = select(Plan.id).where(Plan.household_id == household_id, Plan.status == HAND).scalar_subquery()
        in_period = [
            PlanDay.household_id == household_id,
            PlanDay.plan_id == hand,
            PlanDay.day >= start,
            PlanDay.day <= draft.last_day,
        ]
        if not draft.keep_hand_added_dinners:
            await self._session.execute(delete(PlanDay).where(*in_period))
        else:
            # A copy the draft's operations changed keeps the draft's day: the hand-added day there is replaced.
            decided = select(PlanDay.day).where(
                PlanDay.household_id == household_id,
                PlanDay.plan_id == draft_id,
                PlanDay.copy_edited,
            )
            await self._session.execute(delete(PlanDay).where(*in_period, PlanDay.day.in_(decided)))
            hand_days = list(await self._session.scalars(select(PlanDay.day).where(*in_period)))
            if hand_days:
                await self._session.execute(
                    delete(PlanDayFreezerMeal).where(
                        PlanDayFreezerMeal.household_id == household_id,
                        PlanDayFreezerMeal.plan_id == draft_id,
                        PlanDayFreezerMeal.day.in_(hand_days),
                    )
                )
                await self._session.execute(
                    delete(PlanDay).where(
                        PlanDay.household_id == household_id,
                        PlanDay.plan_id == draft_id,
                        PlanDay.day.in_(hand_days),
                    )
                )
                await self._session.execute(update(PlanDay).where(*in_period).values(plan_id=draft_id))
            gone = [
                PlanDay.household_id == household_id,
                PlanDay.plan_id == draft_id,
                PlanDay.from_hand,
                PlanDay.day >= start,
            ]
            await self._delete_sides(household_id, *gone)
            await self._session.execute(
                update(PlanDay)
                .where(*gone)
                .values(
                    recipe_id=None,
                    recipe_name=None,
                    servings=None,
                    extra_freezer_servings=None,
                    leftovers_of=None,
                    no_suitable_reasons=None,
                    emptied_by_hand=True,
                    sides_recipe_id=None,
                    sides_for_freezer=False,
                )
            )
        await self._session.execute(
            update(PlanDay)
            .where(PlanDay.household_id == household_id, PlanDay.plan_id == draft_id)
            .values(from_hand=False, copy_edited=False)
        )
        await self._trim_hand(household_id)

    async def delete(self, household_id: str, plan_id: UUID) -> bool:
        # The plan's days go with it (ON DELETE CASCADE).
        result = await self._session.execute(
            delete(Plan).where(Plan.id == plan_id, Plan.household_id == household_id).returning(Plan.id)
        )
        return result.one_or_none() is not None

    async def clear_from(self, household_id: str, plan_id: UUID, today: date) -> bool:
        """Remove the plan's days from `today` on, with the freezer meals they reserve. The plan keeps its id and ends
        yesterday; with no day before today it is deleted. Returns whether the plan is kept."""
        await self._session.execute(
            delete(PlanDayFreezerMeal).where(
                PlanDayFreezerMeal.household_id == household_id,
                PlanDayFreezerMeal.plan_id == plan_id,
                PlanDayFreezerMeal.day >= today,
            )
        )
        await self._session.execute(
            delete(PlanDay).where(
                PlanDay.household_id == household_id, PlanDay.plan_id == plan_id, PlanDay.day >= today
            )
        )
        left = await self._session.scalar(
            select(func.count())
            .select_from(PlanDay)
            .where(PlanDay.household_id == household_id, PlanDay.plan_id == plan_id)
        )
        if not left:
            await self.delete(household_id, plan_id)
            return False
        await self._session.execute(
            update(Plan)
            .where(Plan.id == plan_id, Plan.household_id == household_id)
            .values(last_day=today - timedelta(days=1))
        )
        return True

    async def release_recipe(self, household_id: str, recipe_id: UUID, today: date) -> None:
        in_household = and_(PlanDay.household_id == household_id, PlanDay.recipe_id == recipe_id)
        # The packs the emptied days held (as a main, or as a side recipe) are back (#20).
        with_side = select(PlanDaySide.plan_id, PlanDaySide.day).where(
            PlanDaySide.household_id == household_id, PlanDaySide.side_recipe_id == recipe_id
        )
        held_days = select(PlanDay.plan_id, PlanDay.day).where(
            PlanDay.household_id == household_id,
            PlanDay.day >= today,
            or_(
                PlanDay.recipe_id == recipe_id,
                PlanDay.sides_recipe_id == recipe_id,
                tuple_(PlanDay.plan_id, PlanDay.day).in_(with_side),
            ),
        )
        await self._session.execute(
            delete(FreezerPackDeduction).where(
                FreezerPackDeduction.household_id == household_id,
                tuple_(FreezerPackDeduction.plan_id, FreezerPackDeduction.day).in_(held_days),
            )
        )
        await self._delete_sides(household_id, in_household, PlanDay.day >= today)
        await self._session.execute(
            update(PlanDay)
            .where(in_household, PlanDay.day >= today)
            .values(
                recipe_id=None,
                recipe_name=None,
                servings=None,
                extra_freezer_servings=None,
                sides_for_freezer=False,
            )
        )
        # The days that ate the recipe have no sides left either.
        eating = [
            PlanDay.household_id == household_id,
            PlanDay.sides_recipe_id == recipe_id,
            PlanDay.day >= today,
        ]
        await self._delete_sides(household_id, *eating)
        await self._session.execute(update(PlanDay).where(*eating).values(sides_recipe_id=None))
        # A hand-added day exists only while it has a dinner, so the ones just emptied are gone.
        await self._delete_hand_days(household_id, today, date.max, only_empty=True)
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

    async def set_sides(
        self, household_id: str, plan_id: UUID, day: date, sides: Sequence[PreferredSideFields]
    ) -> None:
        this_day = [PlanDay.household_id == household_id, PlanDay.plan_id == plan_id, PlanDay.day == day]
        await self._delete_sides(household_id, *this_day)
        if sides:
            await self._session.execute(
                insert(PlanDaySide),
                [
                    {"plan_id": plan_id, "household_id": household_id, "day": day, **side_columns(side)}
                    for side in sides
                ],
            )
        await self._session.execute(
            update(PlanDay)
            .where(*this_day)
            .values(copy_edited=or_(PlanDay.copy_edited, PlanDay.from_hand), from_hand=False)
        )

    async def set_day_sides(
        self, household_id: str, plan_id: UUID, day: date, recipe_id: UUID | None, sides: Sequence[DaySide]
    ) -> None:
        this_day = [PlanDay.household_id == household_id, PlanDay.plan_id == plan_id, PlanDay.day == day]
        await self._delete_sides(household_id, *this_day)
        await self._session.execute(update(PlanDay).where(*this_day).values(sides_recipe_id=recipe_id))
        rows = _side_rows(plan_id, household_id, [PlanDayFields(day=day, dinner=None, sides=tuple(sides))])
        if rows:
            await self._session.execute(insert(PlanDaySide), rows)

    async def _delete_sides(self, household_id: str, *days: ColumnElement[bool]) -> None:
        """Delete the sides of the plan days that `days` (conditions on PlanDay) picks."""
        picked = select(PlanDay.plan_id, PlanDay.day).where(*days)
        await self._session.execute(
            delete(PlanDaySide).where(
                PlanDaySide.household_id == household_id, tuple_(PlanDaySide.plan_id, PlanDaySide.day).in_(picked)
            )
        )

    async def save_days(self, household_id: str, plan_id: UUID, days: Sequence[PlanDayFields]) -> None:
        if not days:
            return
        # A day written over a draft's copy of a hand-added day (#135) is an edit of the copy: the draft's day wins.
        copies = set(
            await self._session.scalars(
                select(PlanDay.day).where(
                    PlanDay.household_id == household_id,
                    PlanDay.plan_id == plan_id,
                    PlanDay.day.in_([day.day for day in days]),
                    or_(PlanDay.from_hand, PlanDay.copy_edited),
                )
            )
        )
        await self._session.execute(
            delete(PlanDay).where(
                PlanDay.household_id == household_id,
                PlanDay.plan_id == plan_id,
                PlanDay.day.in_([day.day for day in days]),
            )
        )
        rows = [_row(plan_id, household_id, day) for day in days]
        for row in rows:
            if row["day"] in copies and not row["from_hand"]:
                row["copy_edited"] = True
        # The deleted days' sides went with them (ON DELETE CASCADE).
        await self._session.execute(insert(PlanDay), rows)
        if sides := _side_rows(plan_id, household_id, days):
            await self._session.execute(insert(PlanDaySide), sides)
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
        # An ended plan stays active with its last day in the past, so its days count like the current plan's (#360).
        # Another plan's days inside this plan's period are left out: when both have the day, this plan's counts. So
        # are the active plan's days after the period of a draft that deletes them when it is confirmed
        # (keep_later_dinners). Hand-added days have no period of their own: only the dates they have are theirs.
        before, after = PlanDay.day < plan.first_day, PlanDay.day > plan.last_day
        if plan.status == HAND:
            others = Plan.status == ACTIVE
        elif plan.status == DRAFT:
            others = or_(
                and_(Plan.status == ACTIVE, or_(before, after if plan.keep_later_dinners else false())),
                and_(Plan.status == HAND, or_(before, after)),
            )
        else:
            others = and_(Plan.status.in_(CONFIRMED_STATUSES), or_(before, after))
        # Several plans can still have a date: a draft confirmed after the active plan ended keeps its days before
        # today. The date counts once: from this plan, else from the plan confirmed last, else as hand-added. Which one
        # is settled before the days without a recipe are dropped, since an empty day replaces a dinner too.
        dates = (
            select(PlanDay.day, PlanDay.recipe_id)
            .distinct(PlanDay.day)
            .join(Plan, and_(Plan.id == PlanDay.plan_id, Plan.household_id == PlanDay.household_id))
            .where(
                PlanDay.household_id == household_id,
                PlanDay.day >= since,
                PlanDay.day <= until,
                or_(PlanDay.plan_id == plan.id, others),
            )
            .order_by(
                PlanDay.day,
                (PlanDay.plan_id == plan.id).desc(),
                Plan.status == HAND,
                Plan.confirmed_at.desc(),
                PlanDay.plan_id,
            )
            .subquery()
        )
        result = await self._session.execute(
            select(dates.c.day, dates.c.recipe_id).where(dates.c.recipe_id.is_not(None)).order_by(dates.c.day)
        )
        return [(day, recipe_id) for day, recipe_id in result]

    async def save_hand_day(self, household_id: str, day: PlanDayFields) -> UUID:
        # The plan is made with its first day, and its period then covers every day it has.
        plan_id = await self._session.scalar(
            select(Plan.id).where(Plan.household_id == household_id, Plan.status == HAND)
        )
        if plan_id is None:
            # `plans_one_hand_key` allows one per household. The caller holds `lock_plans`, so no other request
            # gets here at once; ON CONFLICT makes a second attempt find the first one's plan rather than fail.
            plan_id = await self._session.scalar(
                postgresql.insert(Plan)
                .values(
                    household_id=household_id,
                    status=HAND,
                    first_day=day.day,
                    last_day=day.day,
                    confirmed_at=func.now(),
                )
                .on_conflict_do_nothing(index_elements=[Plan.household_id], index_where=text("status = 'hand'"))
                .returning(Plan.id)
            )
            if plan_id is None:
                plan_id = await self._session.scalar(
                    select(Plan.id).where(Plan.household_id == household_id, Plan.status == HAND)
                )
        await self._session.execute(
            update(Plan)
            .where(Plan.id == plan_id, Plan.household_id == household_id)
            .values(first_day=func.least(Plan.first_day, day.day), last_day=func.greatest(Plan.last_day, day.day))
        )
        await self.save_days(household_id, plan_id, [day])
        return plan_id

    async def delete_hand_day(self, household_id: str, day: date) -> bool:
        return await self._delete_hand_days(household_id, day, day) > 0

    async def _delete_hand_days(self, household_id: str, since: date, until: date, *, only_empty: bool = False) -> int:
        """Delete the hand-added days from `since` to `until` (the ones without a dinner when `only_empty`), and trim
        the hand plan's period to what is left, or delete it with its last day."""
        hand = select(Plan.id).where(Plan.household_id == household_id, Plan.status == HAND).scalar_subquery()
        conditions = [
            PlanDay.household_id == household_id,
            PlanDay.plan_id == hand,
            PlanDay.day >= since,
            PlanDay.day <= until,
        ]
        if only_empty:
            conditions.append(PlanDay.recipe_name.is_(None))
        deleted = await self._session.execute(delete(PlanDay).where(*conditions).returning(PlanDay.day))
        count = len(deleted.all())
        if count:
            await self._trim_hand(household_id)
        return count

    async def _trim_hand(self, household_id: str) -> None:
        """Give the hand plan the period of the days it has left, or delete it when it has none."""
        hand = select(Plan.id).where(Plan.household_id == household_id, Plan.status == HAND).scalar_subquery()
        bounds = (
            await self._session.execute(
                select(func.min(PlanDay.day), func.max(PlanDay.day)).where(
                    PlanDay.household_id == household_id, PlanDay.plan_id == hand
                )
            )
        ).one()
        if bounds[0] is None:
            await self._session.execute(delete(Plan).where(Plan.household_id == household_id, Plan.status == HAND))
        else:
            await self._session.execute(
                update(Plan)
                .where(Plan.household_id == household_id, Plan.status == HAND)
                .values(first_day=bounds[0], last_day=bounds[1])
            )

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
                PlanDay.from_hand,
                PlanDay.copy_edited,
                PlanDay.leftovers_of,
                PlanDay.extra_freezer_servings,
                PlanDay.sides_recipe_id,
                PlanDay.sides_for_freezer,
            )
            .outerjoin(Recipe, and_(Recipe.id == PlanDay.recipe_id, Recipe.household_id == PlanDay.household_id))
            .where(PlanDay.household_id == household_id, PlanDay.plan_id.in_([row.id for row in rows]))
            .order_by(PlanDay.plan_id, PlanDay.day)
        )
        days: dict[UUID, list[PlanDayFields]] = defaultdict(list)
        meals = await self._meals_of_days(household_id, [row.id for row in rows])
        sides: dict[tuple[UUID, date], list[DaySide]] = defaultdict(list)
        for side in await self._session.execute(
            shown_sides([row.id for row in rows]).where(PlanDaySide.household_id == household_id)
        ):
            sides[side.plan_id, side.day].append(
                DaySide(side_of(side.ingredient_id, side.side_recipe_id), side.leftovers)
            )
        for row in result:
            day_sides = tuple(sides.get((row.plan_id, row.day), ()))
            dinner = (
                None
                if row.recipe_name is None
                else PlanDinnerFields(
                    recipe_id=row.recipe_id,
                    recipe_name=row.recipe_name,
                    servings=row.servings,
                    sides=tuple(side.side for side in day_sides),
                    extra_freezer_servings=row.extra_freezer_servings,
                    sides_for_freezer=row.sides_for_freezer,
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
                    from_hand=row.from_hand,
                    copy_edited=row.copy_edited,
                    leftovers_of=row.leftovers_of,
                    meals=tuple(meals.get((row.plan_id, row.day), ())),
                    sides=day_sides if dinner is None else (),
                    sides_recipe_id=row.sides_recipe_id,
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
                keep_hand_added_dinners=row.keep_hand_added_dinners,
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
