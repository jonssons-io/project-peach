"""What the shopping lists should hold (#76): pure functions, no database.

`build_wanted` works out which lists there are and what every list needs. ShoppingService.sync then reconciles the
stored lists with the result. The rules are written out in the contract (`ShoppingList` in openapi/peach.yaml).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from typing import Protocol
from uuid import UUID

from app.repositories.protocols import IngredientSideFields, RecipeSideFields, StoredRecipe
from app.services.packs import Taken
from app.services.planner import Shopping

BIG = "big"
PERISHABLES = "perishables"
# The stored amounts have four decimals.
QUANTUM = Decimal("0.0001")
# A plain ingredient side is one row with no amount. It is stored as an amount of 1 (so that it is bought or found at
# home like any row and then not shown), and written out as no amount.
PLAIN_AMOUNT = Decimal(1)
WEEK_DAYS = 7


@dataclass(frozen=True)
class PlanSpan:
    """The active plan's id and period."""

    id: UUID
    first_day: date
    last_day: date


@dataclass(frozen=True)
class ListSpec:
    """One list that should exist. The big list is keyed by its kind (its day moves), a weekly list by its day.
    `plan_id` is None for a list that is not the plan's own."""

    kind: str
    shopping_day: date
    first_day: date
    last_day: date
    plan_id: UUID | None

    @property
    def key(self) -> str | date:
        return BIG if self.kind == BIG else self.shopping_day


@dataclass(frozen=True)
class WantedLine:
    """What a list needs of an ingredient, less what the freezer covers. `plain` is a plain ingredient side: no amount,
    no unit, one row per ingredient and list."""

    amount: Decimal | None
    name: str
    unit: str | None
    store_category_id: UUID
    plain: bool = False


LineKey = tuple[str | date, UUID, bool]


@dataclass(frozen=True)
class Wanted:
    """The lists there should be, in date order, and the lines each should hold."""

    lists: tuple[ListSpec, ...]
    lines: Mapping[LineKey, WantedLine]
    # The household's fresh ingredients and today (#80): fresh goods bought for a dinner that went elsewhere are carried
    # onto a later list that needs them.
    fresh: frozenset[UUID] = frozenset()
    today: date | None = None


class DinnerLike(Protocol):
    plan_id: UUID
    day: date
    recipe_id: UUID
    servings: int
    side: object


class IngredientLike(Protocol):
    name: str
    base_unit: object
    fresh: bool
    store_category_id: UUID


def weekly_day_of(day: date, weekly_weekday: int) -> date:
    """The weekly shopping day on or before `day`."""
    return day - timedelta(days=(day.weekday() - weekly_weekday) % WEEK_DAYS)


def dinner_lines(
    recipes: Mapping[UUID, StoredRecipe], recipe_id: UUID, servings: int, side: object
) -> dict[UUID, Fraction]:
    """What a dinner needs of every ingredient: its recipe's lines and its side recipe's, each scaled from the
    recipe's own servings. A plain ingredient side has no amount (see `build_wanted`)."""
    parts: list[StoredRecipe] = []
    recipe = recipes.get(recipe_id)
    if recipe is None:
        return {}
    parts.append(recipe)
    if isinstance(side, RecipeSideFields) and side.recipe_id in recipes:
        parts.append(recipes[side.recipe_id])
    totals: dict[UUID, Fraction] = {}
    for part in parts:
        for line in part.lines:
            scaled = Fraction(line.amount) * servings / part.servings
            totals[line.ingredient_id] = totals.get(line.ingredient_id, Fraction(0)) + scaled
    return totals


def _decimal(total: Fraction) -> Decimal:
    return (Decimal(total.numerator) / Decimal(total.denominator)).quantize(QUANTUM, rounding=ROUND_HALF_UP)


def build_wanted(
    plan: PlanSpan | None,
    dinners: Iterable[DinnerLike],
    packs: Mapping[tuple[UUID, date], Iterable[Taken]],
    recipes: Mapping[UUID, StoredRecipe],
    ingredients: Mapping[UUID, IngredientLike],
    *,
    today: date,
    big_weekday: int,
    weekly_weekday: int,
) -> Wanted:
    """The lists and lines of a household whose active plan is `plan` (None for none) and whose confirmed cooking days
    are `dinners` (the active plan's and the hand-added ones).

    The plan's own lists always exist: the big shop (`Shopping.of_plan`) and a weekly list for each weekly weekday after
    it up to the plan's last day. Every other list is made for the dinners no plan list covers, one per shopping
    week, and only when a dinner there needs something; it is not the plan's own (`plan_id` None). A dinner's need of
    an ingredient is taken down by what its packs cover (never below 0). A dinner before today counts for nothing. A
    plain ingredient side adds its ingredient with no amount.
    """
    big_day = None
    specs: dict[str | date, ListSpec] = {}
    if plan is not None:
        shopping = Shopping.of_plan(plan.first_day, today, big_weekday=big_weekday, weekly_weekday=weekly_weekday)
        big_day = shopping.big_day
        specs[BIG] = ListSpec(BIG, big_day, plan.first_day, plan.last_day, plan.id)
        day = big_day + timedelta(days=1)
        while day <= plan.last_day:
            if day.weekday() == weekly_weekday:
                specs[day] = ListSpec(PERISHABLES, day, day, day + timedelta(days=WEEK_DAYS - 1), plan.id)
            day += timedelta(days=1)

    def list_key(day: date, fresh: bool) -> str | date:
        """The list a dinner's ingredient goes on."""
        if plan is not None:
            if not fresh and plan.first_day <= day <= plan.last_day:
                return BIG
            weekly = weekly_day_of(day, weekly_weekday)
            if big_day is not None and (day < big_day or weekly <= big_day):
                return BIG
            return weekly
        return weekly_day_of(day, weekly_weekday)

    totals: dict[LineKey, Fraction] = {}
    plain: set[LineKey] = set()
    reach: dict[str | date, list[date]] = {}

    def reached(key: str | date, day: date) -> None:
        if key not in specs:
            # A list that is not the plan's own, made for this dinner's week.
            assert isinstance(key, date)
            specs[key] = ListSpec(PERISHABLES, key, key, key + timedelta(days=WEEK_DAYS - 1), None)
        reach.setdefault(key, []).append(day)

    for dinner in dinners:
        if dinner.day < today:
            continue
        covered: dict[UUID, int] = {}
        for pack in packs.get((dinner.plan_id, dinner.day), ()):
            covered[pack.ingredient_id] = covered.get(pack.ingredient_id, 0) + pack.amount
        for ingredient_id, need in dinner_lines(recipes, dinner.recipe_id, dinner.servings, dinner.side).items():
            ingredient = ingredients.get(ingredient_id)
            left = need - covered.get(ingredient_id, 0)
            if ingredient is None or left <= 0:
                continue
            key = list_key(dinner.day, ingredient.fresh)
            reached(key, dinner.day)
            line_key = (key, ingredient_id, False)
            totals[line_key] = totals.get(line_key, Fraction(0)) + left
        if isinstance(dinner.side, IngredientSideFields) and dinner.side.ingredient_id in ingredients:
            key = list_key(dinner.day, ingredients[dinner.side.ingredient_id].fresh)
            reached(key, dinner.day)
            plain.add((key, dinner.side.ingredient_id, True))

    # The big list reaches the dinners it buys for, a hand-added one before or after the plan too.
    if BIG in specs and plan is not None:
        days = reach.get(BIG, [])
        specs[BIG] = ListSpec(
            BIG, specs[BIG].shopping_day, min([plan.first_day, *days]), max([plan.last_day, *days]), plan.id
        )

    lines: dict[LineKey, WantedLine] = {}
    for line_key, total in totals.items():
        amount = _decimal(total)
        if amount <= 0:
            continue
        ingredient = ingredients[line_key[1]]
        unit = getattr(ingredient.base_unit, "value", ingredient.base_unit)
        lines[line_key] = WantedLine(amount, ingredient.name, unit, ingredient.store_category_id)
    for line_key in plain:
        ingredient = ingredients[line_key[1]]
        lines[line_key] = WantedLine(None, ingredient.name, None, ingredient.store_category_id, plain=True)

    # Only a plan list exists without a line; any other list is dropped when no line is left on it.
    used = {line_key[0] for line_key in lines}
    wanted = [spec for key, spec in specs.items() if spec.plan_id is not None or key in used]
    ordered = sorted(wanted, key=lambda spec: (spec.shopping_day, spec.kind != BIG))
    fresh = frozenset(ingredient_id for ingredient_id, ingredient in ingredients.items() if ingredient.fresh)
    return Wanted(tuple(ordered), lines, fresh, today)
