"""What the household may change by hand on a day (#414): the checks that `setPlanDaySides` and `swapPlanDays` refuse
by, and the choices the plan's answers list with them. Plain code, no I/O.

Each check answers a `Refusal`, or None when the change is accepted. The endpoints raise it, and a list holds exactly
the choices that get None, so what is listed and what is refused can't differ. Never write a check a second time.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from uuid import UUID

from app.problems import ProblemCode
from app.repositories.protocols import (
    DaySide,
    PlanDayFields,
    PlanDinnerFields,
    PreferredSideFields,
    StoredRecipe,
)
from app.services.leftovers import NOT_COOKING
from app.services.planner import Candidate, SideRecipes, can_arrive
from app.services.sides import in_order

PAST_DAY = "{day} is before today ({today}). Days before today can't change."
SIDES_NOT_A_SIDE = "sides[{index}] is not one of the sides of {recipe}."
SIDES_TWICE = "sides[{index}] is already in the list. Each side is listed once."
SIDES_NOT_LEFTOVERS = "sides[{index}] can't be eaten as leftovers on {day}: no cooking day makes it for that day."
SIDES_SEVERAL_VARIED = "A dinner has at most one varied side (one with always false on the recipe)."
NOT_COOKING_DAY = "{day} has a no dinner or need leftovers event, so its dinner changes only through that event."
NOT_A_PLAN_DAY = "{day} is not a day of the plan: it runs from {first_day} to {last_day}."
SAME_DAY = "from and to are the same day."
NOT_COOKING_ITS_OWN = "{day} doesn't cook a recipe of its own, so it has no dinner to move."
NEEDS_COOKING = "{recipe} can't be placed on {day}: the day has a no cooking event, and {what}."


@dataclass(frozen=True)
class Refusal:
    """Why a change is refused: the `422`'s detail, and its problem code when it has one."""

    detail: str
    code: ProblemCode | None = None


def past_day_refusal(day: date, today: date) -> Refusal | None:
    return Refusal(PAST_DAY.format(day=day.isoformat(), today=today.isoformat())) if day < today else None


def needs_cooking_refusal(name: str, cooking_minutes: int, day: date) -> Refusal:
    """For a recipe that a day without cooking can't have (#343)."""
    what = "it takes time to cook" if cooking_minutes else "a side of it needs cooking"
    return Refusal(NEEDS_COOKING.format(recipe=name, day=day.isoformat(), what=what), ProblemCode.NEEDS_COOKING)


# ── setPlanDaySides ──


@dataclass(frozen=True)
class SideChoice:
    """A side a day is to have. `leftovers` None leaves it to what the day has, or to how the side starts."""

    side: PreferredSideFields
    leftovers: bool | None = None


def starts_as_leftovers(
    side: PreferredSideFields, cooked: Collection[PreferredSideFields], side_recipes: SideRecipes
) -> bool:
    """Whether a side that a day gets is eaten as leftovers when nobody says: a leftover friendly one that the cooking
    day makes. `cooked` is the sides of the day it eats from, empty on a day that eats no day's leftovers."""
    return side in cooked and side_recipes.is_friendly(side)


def sides_refusal(
    day: date,
    recipe: StoredRecipe,
    chosen: Sequence[SideChoice],
    current: Collection[PreferredSideFields],
    cooked: Collection[PreferredSideFields] = (),
) -> Refusal | None:
    """Whether a day can have exactly these sides of the recipe it cooks or eats: any of the recipe's, each once, and at
    most one varied one. Varied sides the day already has (`current`) may all stay, since a recipe edit can leave a day
    with several. Only a side that the cooking day makes (`cooked`) can be leftovers."""
    on_recipe = {side.side: side for side in recipe.sides}
    seen: set[PreferredSideFields] = set()
    for index, choice in enumerate(chosen):
        if choice.side not in on_recipe:
            return Refusal(SIDES_NOT_A_SIDE.format(index=index, recipe=recipe.name))
        if choice.side in seen:
            return Refusal(SIDES_TWICE.format(index=index))
        seen.add(choice.side)
    varied = {side for side in seen if not on_recipe[side].always}
    if len(varied) > 1 and not varied <= set(current):
        return Refusal(SIDES_SEVERAL_VARIED)
    for index, choice in enumerate(chosen):
        if choice.leftovers and choice.side not in cooked:
            return Refusal(SIDES_NOT_LEFTOVERS.format(index=index, day=day.isoformat()))
    return None


def _with_others(sides: Sequence[DaySide], side: PreferredSideFields, choice: SideChoice) -> list[SideChoice]:
    """The day's sides as they are, with `choice` in the place of `side`."""
    return [*(SideChoice(other.side, other.leftovers) for other in sides if other.side != side), choice]


def can_be_leftovers(
    day: date,
    recipe: StoredRecipe,
    sides: Sequence[DaySide],
    cooked: Collection[PreferredSideFields],
    today: date,
) -> frozenset[PreferredSideFields]:
    """The ones of the day's `sides` that `setPlanDaySides` takes as leftovers while the others stay as they are, also
    one that is leftovers already (#430)."""
    if past_day_refusal(day, today) is not None:
        return frozenset()
    current = [side.side for side in sides]
    return frozenset(
        side
        for side in current
        if sides_refusal(day, recipe, _with_others(sides, side, SideChoice(side, leftovers=True)), current, cooked)
        is None
    )


def replacements(
    day: date,
    side: PreferredSideFields,
    recipe: StoredRecipe,
    sides: Sequence[DaySide],
    cooked: Collection[PreferredSideFields],
    side_recipes: SideRecipes,
    today: date,
) -> tuple[DaySide, ...]:
    """What can replace `side`, one of the `sides` the day has, when it needs cooking on a day without cooking: the
    sides of the recipe that `setPlanDaySides` takes in its place while the others stay as they are, and that the day
    doesn't have to cook, in the order a dinner shows its sides."""
    if past_day_refusal(day, today) is not None:
        return ()
    current = [other.side for other in sides]
    options = [
        DaySide(option.side, leftovers=starts_as_leftovers(option.side, cooked, side_recipes))
        for option in in_order(recipe.sides)
        if option.side != side
    ]
    return tuple(
        option
        for option in options
        if (option.leftovers or not side_recipes.needs_cooking(option.side))
        and sides_refusal(
            day, recipe, _with_others(sides, side, SideChoice(option.side, option.leftovers)), current, cooked
        )
        is None
    )


# ── swapPlanDays ──


def same_day_refusal(first: date, second: date) -> Refusal | None:
    return Refusal(SAME_DAY) if first == second else None


@dataclass(frozen=True)
class SwapDays:
    """A plan's days as a swap sees them: the period, the kinds of events on each day, and today."""

    first_day: date
    last_day: date
    kinds: Mapping[date, Collection[str]] = field(default_factory=dict)
    today: date = date.min

    def refusal(self, first: date, second: date) -> Refusal | None:
        """Whether a swap can be between these two days, whatever they have for dinner."""
        if (same := same_day_refusal(first, second)) is not None:
            return same
        for day in (first, second):
            if not self.first_day <= day <= self.last_day:
                return Refusal(
                    NOT_A_PLAN_DAY.format(
                        day=day.isoformat(), first_day=self.first_day.isoformat(), last_day=self.last_day.isoformat()
                    )
                )
            if (past := past_day_refusal(day, self.today)) is not None:
                return past
        for day in (first, second):
            if not NOT_COOKING.isdisjoint(self.kinds.get(day, ())):
                return Refusal(NOT_COOKING_DAY.format(day=day.isoformat()))
        return None

    def dinners_refusal(
        self,
        first: date,
        second: date,
        moving: PlanDinnerFields | None,
        other: PlanDinnerFields | None,
        recipes: Mapping[UUID, Candidate],
        side_recipes: SideRecipes,
    ) -> Refusal | None:
        """Whether `moving`, the dinner of `first`, can move to `second`, and `other`, the dinner there if it cooks one,
        back to `first`. A day without cooking has to be able to have the dinner that arrives (#343)."""
        if moving is None or moving.recipe_id is None:
            return Refusal(NOT_COOKING_ITS_OWN.format(day=first.isoformat()))
        for dinner, day in ((moving, second), (other, first)):
            recipe = None if dinner is None or dinner.recipe_id is None else recipes.get(dinner.recipe_id)
            if dinner is None or recipe is None:
                continue
            no_cooking = "noCooking" in self.kinds.get(day, ())
            if not can_arrive(recipe, dinner.sides, side_recipes, no_cooking=no_cooking):
                return needs_cooking_refusal(recipe.name, recipe.cooking_minutes, day)
        return None


def swap_dates(
    days: Sequence[PlanDayFields], swap: SwapDays, recipes: Mapping[UUID, Candidate], side_recipes: SideRecipes
) -> dict[date, list[date]]:
    """For each of a plan's days, the days that `swapPlanDays` accepts as `to` with it as `from`, in the days' order."""
    return {
        first.day: [
            second.day
            for second in days
            if swap.refusal(first.day, second.day) is None
            and swap.dinners_refusal(first.day, second.day, first.dinner, second.dinner, recipes, side_recipes) is None
        ]
        for first in days
    }
