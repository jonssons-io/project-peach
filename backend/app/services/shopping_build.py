"""What the shopping lists should hold (#76): pure functions, no database.

`build_wanted` works out which lists there are and what every list needs. ShoppingService.sync then reconciles the
stored lists with the result. The rules are written out in the contract (`ShoppingList` in openapi/peach.yaml).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Protocol
from uuid import UUID

from app.repositories.protocols import StoredRecipe
from app.services.packs import Taken
from app.services.planner import Shopping
from app.services.sides import DinnerSide, dinner_parts, rounded, unmeasured

BIG = "big"
PERISHABLES = "perishables"
# A plain ingredient side without an amount is one row with no amount. It is stored as an amount of 1 (so that it is
# bought or found at home like any row and then not shown) for each dinner that has it, and written out as no amount.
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
    """What a list needs of an ingredient, less what the freezer covers. `plain` is a plain side without an amount:
    no amount, no unit, one row per ingredient and list."""

    amount: Decimal | None
    name: str
    unit: str | None
    store_category_id: UUID
    plain: bool = False
    # How many dinners have the plain side.
    dinners: int = 1

    @property
    def planned(self) -> Decimal:
        """The amount as a row stores it."""
        return PLAIN_AMOUNT * self.dinners if self.amount is None else self.amount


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
    # What each day from today on needs of each line, and what each day before today needed (#395, shopping_used.py).
    needs: Mapping[LineKey, Mapping[date, Fraction]] = field(default_factory=dict)
    past: Mapping[LineKey, Mapping[date, Fraction]] = field(default_factory=dict)
    # What the packs no rebuild has counted yet take off each line, and what stays free in them per ingredient.
    frozen: Mapping[LineKey, Decimal] = field(default_factory=dict)
    spare: Mapping[UUID, Decimal] = field(default_factory=dict)
    # Those packs' sizes: what is counted once this is written.
    counted: Mapping[UUID, int] = field(default_factory=dict)


@dataclass(frozen=True)
class NewPack:
    """A pack that holds more than a rebuild has counted (`counted` of its `size`), and what no dinner takes of it."""

    ingredient_id: UUID
    size: int
    counted: int
    free: int


class DinnerLike(Protocol):
    """A day that makes something. `servings` is 0 on a day that makes only sides (#340)."""

    plan_id: UUID
    day: date
    recipe_id: UUID
    servings: int
    sides: tuple[DinnerSide, ...]


class IngredientLike(Protocol):
    name: str
    base_unit: object
    fresh: bool
    store_category_id: UUID


def weekly_day_of(day: date, weekly_weekday: int) -> date:
    """The weekly shopping day on or before `day`."""
    return day - timedelta(days=(day.weekday() - weekly_weekday) % WEEK_DAYS)


def dinner_lines(
    recipes: Mapping[UUID, StoredRecipe], recipe_id: UUID, servings: int, sides: Sequence[DinnerSide]
) -> dict[UUID, Fraction]:
    """What a dinner needs of every ingredient: its recipe's lines and all its sides, scaled (`dinner_parts`). A plain
    ingredient side without an amount isn't here (see `build_wanted`)."""
    totals: dict[UUID, Fraction] = {}
    for lines, base, wanted in dinner_parts(recipes, recipe_id, servings, sides):
        for ingredient_id, amount in lines:
            totals[ingredient_id] = totals.get(ingredient_id, Fraction(0)) + Fraction(amount) * wanted / base
    return totals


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
    new_packs: Mapping[UUID, NewPack] | None = None,
) -> Wanted:
    """The lists and lines of a household whose active plan is `plan` (None for none) and whose confirmed cooking days
    are `dinners` (the active plan's and the hand-added ones).

    The plan's own lists always exist: the big shop (`Shopping.of_plan`) and a weekly list for each weekly weekday after
    it up to the plan's last day. Every other list is made for the dinners no plan list covers, one per shopping
    week, and only when a dinner there needs something; it is not the plan's own (`plan_id` None). A dinner's need of
    an ingredient is taken down by what its packs cover (never below 0). A dinner before today is on no list; what
    it needed is in `past`, without its packs, which are gone. A plain ingredient side without an amount adds its
    ingredient with no amount, and counts 1 for each dinner.

    `new_packs` are the packs no rebuild has counted yet, by id. What they take off a dinner's need, after what older
    packs cover, is in `frozen`, and what stays free in them in `spare`.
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

    needs: dict[LineKey, dict[date, Fraction]] = defaultdict(dict)
    past: dict[LineKey, dict[date, Fraction]] = defaultdict(dict)
    packed: dict[LineKey, Fraction] = {}
    new_packs = new_packs or {}
    # What is left of each new pack that a rebuild has counted already; the earlier dinners take that.
    known = {pack_id: Fraction(pack.counted) for pack_id, pack in new_packs.items()}
    covering: dict[UUID, Fraction] = {pack_id: Fraction(0) for pack_id in new_packs}
    reach: dict[str | date, list[date]] = {}

    def reached(key: str | date, day: date) -> None:
        if key not in specs:
            # A list that is not the plan's own, made for this dinner's week.
            assert isinstance(key, date)
            specs[key] = ListSpec(PERISHABLES, key, key, key + timedelta(days=WEEK_DAYS - 1), None)
        reach.setdefault(key, []).append(day)

    def add(to: dict[LineKey, dict[date, Fraction]], line_key: LineKey, day: date, amount: Fraction) -> None:
        # A day of the plan and a hand-added dinner can be on the same date.
        to[line_key][day] = to[line_key].get(day, Fraction(0)) + amount

    for dinner in sorted(dinners, key=lambda dinner: dinner.day):
        if dinner.day < today:
            for ingredient_id, need in dinner_lines(recipes, dinner.recipe_id, dinner.servings, dinner.sides).items():
                if ingredient_id in ingredients:
                    key = list_key(dinner.day, ingredients[ingredient_id].fresh)
                    add(past, (key, ingredient_id, False), dinner.day, need)
            for ingredient_id in unmeasured(recipes, dinner.recipe_id, dinner.sides):
                if ingredient_id in ingredients:
                    key = list_key(dinner.day, ingredients[ingredient_id].fresh)
                    add(past, (key, ingredient_id, True), dinner.day, Fraction(1))
            continue
        taken: dict[UUID, list[Taken]] = defaultdict(list)
        # The packs that were there before cover the need first.
        for pack in sorted(packs.get((dinner.plan_id, dinner.day), ()), key=lambda pack: pack.pack_id in new_packs):
            taken[pack.ingredient_id].append(pack)
        for ingredient_id, need in dinner_lines(recipes, dinner.recipe_id, dinner.servings, dinner.sides).items():
            ingredient = ingredients.get(ingredient_id)
            if ingredient is None:
                continue
            key = list_key(dinner.day, ingredient.fresh)
            line_key = (key, ingredient_id, False)
            left = need
            for pack in taken[ingredient_id]:
                covers = min(left, Fraction(pack.amount))
                left -= covers
                if pack.pack_id in new_packs:
                    old = min(covers, known[pack.pack_id])
                    known[pack.pack_id] -= old
                    covering[pack.pack_id] += covers - old
                    packed[line_key] = packed.get(line_key, Fraction(0)) + covers - old
            if left <= 0:
                continue
            reached(key, dinner.day)
            add(needs, line_key, dinner.day, left)
        for ingredient_id in unmeasured(recipes, dinner.recipe_id, dinner.sides):
            if ingredient_id not in ingredients:
                continue
            key = list_key(dinner.day, ingredients[ingredient_id].fresh)
            reached(key, dinner.day)
            add(needs, (key, ingredient_id, True), dinner.day, Fraction(1))

    # The big list reaches the dinners it buys for, a hand-added one before or after the plan too.
    if BIG in specs and plan is not None:
        days = reach.get(BIG, [])
        specs[BIG] = ListSpec(
            BIG, specs[BIG].shopping_day, min([plan.first_day, *days]), max([plan.last_day, *days]), plan.id
        )

    lines: dict[LineKey, WantedLine] = {}
    totals = {line_key: sum(days.values(), Fraction(0)) for line_key, days in needs.items()}
    for line_key, total in totals.items():
        amount = rounded(total)
        if amount <= 0:
            continue
        ingredient = ingredients[line_key[1]]
        if line_key[2]:
            lines[line_key] = WantedLine(None, ingredient.name, None, ingredient.store_category_id, True, int(total))
            continue
        unit = getattr(ingredient.base_unit, "value", ingredient.base_unit)
        lines[line_key] = WantedLine(amount, ingredient.name, unit, ingredient.store_category_id)

    # Only a plan list exists without a line; any other list is dropped when no line is left on it.
    used = {line_key[0] for line_key in lines}
    wanted = [spec for key, spec in specs.items() if spec.plan_id is not None or key in used]
    ordered = sorted(wanted, key=lambda spec: (spec.shopping_day, spec.kind != BIG))
    fresh = frozenset(ingredient_id for ingredient_id, ingredient in ingredients.items() if ingredient.fresh)
    spare: dict[UUID, Decimal] = {}
    for pack_id, pack in new_packs.items():
        free = min(Fraction(pack.free), pack.size - pack.counted - covering[pack_id])
        if free > 0:
            spare[pack.ingredient_id] = spare.get(pack.ingredient_id, Decimal(0)) + rounded(free)
    # As the difference it makes to the line's rounded amount.
    frozen = {
        line_key: rounded(totals.get(line_key, Fraction(0)) + amount) - rounded(totals.get(line_key, Fraction(0)))
        for line_key, amount in packed.items()
    }
    counted = {pack_id: pack.size for pack_id, pack in new_packs.items()}
    return Wanted(tuple(ordered), lines, fresh, today, dict(needs), dict(past), frozen, spare, counted)
