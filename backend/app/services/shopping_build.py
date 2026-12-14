"""What the shopping lists of the active plan should hold (#76): pure functions, no database.

`shopping_days` says which lists there are, `place` which list a dinner's ingredient goes on, and `wanted_lines` adds up
what every list needs. ShoppingService.sync then reconciles the stored lists with the result. The rules are written out
in the contract (`ShoppingList` in openapi/peach.yaml).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from typing import Protocol
from uuid import UUID

from app.repositories.protocols import RecipeSideFields, StoredRecipe
from app.services.packs import Taken
from app.services.planner import Shopping

BIG = "big"
PERISHABLES = "perishables"
# The stored amounts have four decimals.
QUANTUM = Decimal("0.0001")


@dataclass(frozen=True)
class ListSpec:
    """One list the active plan should have. The big list is keyed by its kind (its day moves), a weekly list by its
    day."""

    kind: str
    shopping_day: date
    first_day: date
    last_day: date

    @property
    def key(self) -> str | date:
        return BIG if self.kind == BIG else self.shopping_day


@dataclass(frozen=True)
class WantedLine:
    """What a list needs of an ingredient, less what the freezer covers."""

    amount: Decimal
    name: str
    unit: str
    store_category_id: UUID


@dataclass(frozen=True)
class Wanted:
    """The lists of the active plan and the lines each should hold, keyed by (list key, ingredient id)."""

    plan_id: UUID
    lists: tuple[ListSpec, ...]
    lines: Mapping[tuple[str | date, UUID], WantedLine]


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


def shopping_days(
    first_day: date,
    last_day: date,
    *,
    earliest: date,
    latest: date,
    today: date,
    big_weekday: int,
    weekly_weekday: int,
) -> tuple[ListSpec, ...]:
    """The lists of a plan from `first_day` to `last_day`, in date order: the big shop (`Shopping.of_plan`, the last
    big weekday on or before the first day, not before today when the plan hasn't started), then every weekly weekday
    after it up to `latest`, the last confirmed dinner (a hand-added one may come after the plan). `earliest` is the
    first confirmed dinner from today on, which the big list buys for when it comes before the plan."""
    shopping = Shopping.of_plan(first_day, today, big_weekday=big_weekday, weekly_weekday=weekly_weekday)
    end = max(last_day, latest)
    weekly = [
        shopping.big_day + timedelta(days=offset)
        for offset in range(1, (end - shopping.big_day).days + 1)
        if (shopping.big_day + timedelta(days=offset)).weekday() == weekly_weekday
    ]
    specs = [ListSpec(BIG, shopping.big_day, min(first_day, earliest), last_day)]
    for index, day in enumerate(weekly):
        following = weekly[index + 1] - timedelta(days=1) if index + 1 < len(weekly) else end
        specs.append(ListSpec(PERISHABLES, day, day, following))
    return tuple(specs)


def place(specs: Sequence[ListSpec], day: date, *, fresh: bool, first_day: date, last_day: date) -> ListSpec:
    """The list a dinner's ingredient goes on: the one of the latest shopping day on or before the dinner, the big list
    when there is none. A dry or freezable ingredient (not `fresh`) of a dinner inside the plan goes on the big list;
    outside the plan (a hand-added dinner) it goes on its own week's list too."""
    latest = specs[0]
    for spec in specs[1:]:
        if spec.shopping_day <= day:
            latest = spec
    if not fresh and first_day <= day <= last_day:
        return specs[0]
    return latest


def _needs(recipes: Mapping[UUID, StoredRecipe], recipe_id: UUID, servings: int, side: object) -> dict[UUID, Fraction]:
    """What a dinner needs of every ingredient: its recipe's lines and its side recipe's, each scaled from the
    recipe's own servings. A plain ingredient side has no amount, so no line."""
    parts: list[tuple[StoredRecipe, int]] = []
    recipe = recipes.get(recipe_id)
    if recipe is None:
        return {}
    parts.append((recipe, servings))
    if isinstance(side, RecipeSideFields) and side.recipe_id in recipes:
        parts.append((recipes[side.recipe_id], servings))
    totals: dict[UUID, Fraction] = {}
    for part, wanted in parts:
        for line in part.lines:
            scaled = Fraction(line.amount) * wanted / part.servings
            totals[line.ingredient_id] = totals.get(line.ingredient_id, Fraction(0)) + scaled
    return totals


def wanted_lines(
    specs: Sequence[ListSpec],
    dinners: Iterable[DinnerLike],
    packs: Mapping[tuple[UUID, date], Sequence[Taken]],
    recipes: Mapping[UUID, StoredRecipe],
    ingredients: Mapping[UUID, IngredientLike],
    *,
    first_day: date,
    last_day: date,
    today: date,
) -> dict[tuple[str | date, UUID], WantedLine]:
    """The lines of every list. A dinner's need of an ingredient is taken down by what its packs cover (never below
    0), then added to the list the ingredient is placed on. A dinner before today counts for nothing."""
    totals: dict[tuple[str | date, UUID], Fraction] = {}
    for dinner in dinners:
        if dinner.day < today:
            continue
        covered: dict[UUID, int] = {}
        for pack in packs.get((dinner.plan_id, dinner.day), ()):
            covered[pack.ingredient_id] = covered.get(pack.ingredient_id, 0) + pack.amount
        for ingredient_id, need in _needs(recipes, dinner.recipe_id, dinner.servings, dinner.side).items():
            ingredient = ingredients.get(ingredient_id)
            left = need - covered.get(ingredient_id, 0)
            if ingredient is None or left <= 0:
                continue
            spec = place(specs, dinner.day, fresh=ingredient.fresh, first_day=first_day, last_day=last_day)
            key = (spec.key, ingredient_id)
            totals[key] = totals.get(key, Fraction(0)) + left
    lines: dict[tuple[str | date, UUID], WantedLine] = {}
    for (list_key, ingredient_id), total in totals.items():
        amount = (Decimal(total.numerator) / Decimal(total.denominator)).quantize(QUANTUM, rounding=ROUND_HALF_UP)
        if amount <= 0:
            continue
        ingredient = ingredients[ingredient_id]
        unit = getattr(ingredient.base_unit, "value", ingredient.base_unit)
        lines[(list_key, ingredient_id)] = WantedLine(amount, ingredient.name, unit, ingredient.store_category_id)
    return lines
