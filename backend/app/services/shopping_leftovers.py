"""What was bought and is left over after a change to the plan (#80): pure functions, no database.

A row's `bought` is the part of what was settled that was bought (in the basket when the list was finished); the rest
of `settled` was found at home. `used` is what is gone of it (#395, shopping_used.py), what was found at home first.
What a list needs of an ingredient now is `planned + adjust`, and with `settled` less `used` still there, and `bought`
never more than that, the bought amount left over is

    surplus = max(0, bought - max(0, planned + adjust - (settled - bought)))

per list and ingredient. Fresh goods whose surplus a later list needs go onto that list as a `previouslyBought` row
(`plan_carry`); everything else is unused. `unused_bought` compares two `Standing`s, taken before and after a change,
and answers what the change itself left over.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

from app.repositories.protocols import StoredShoppingItem

ZERO = Decimal(0)
RECIPE = "recipe"

RowKey = tuple[UUID, UUID]  # list id, ingredient id


@dataclass(frozen=True)
class Standing:
    """What a change is compared by: the confirmed dinners from today on, each with the ingredients it needs, the
    lists (id and shopping day) and every row."""

    dinners: tuple[tuple[date, UUID, frozenset[UUID]], ...]
    lists: Mapping[UUID, date]
    items: tuple[StoredShoppingItem, ...]


def _ordinary(item: StoredShoppingItem) -> bool:
    """A row of the plan's own need: not a free-text item, not a plain side, not a carried row."""
    return item.ingredient_id is not None and item.origin == RECIPE and not item.previously_bought


def _still_bought(item: StoredShoppingItem) -> Decimal:
    """What is not used up of what was bought."""
    return max(ZERO, min(item.bought, item.settled - item.used))


def _left(item: StoredShoppingItem, planned: Decimal) -> Decimal:
    bought = _still_bought(item)
    at_home = max(ZERO, item.settled - item.used - bought)
    # What is used beyond `settled` was moved to another list and used there, so it is no longer missing here.
    need = planned + item.adjust + max(ZERO, item.used - item.settled)
    return max(ZERO, bought - max(ZERO, need - at_home))


def surplus(
    items: Iterable[StoredShoppingItem], planned: Mapping[RowKey, Decimal] | None = None
) -> dict[RowKey, Decimal]:
    """The bought amount left over, per list and ingredient. `planned` is what the plan now needs per list and
    ingredient (a key it lacks needs 0); without it the rows' own `planned` is used."""
    left: dict[RowKey, Decimal] = {}
    for item in items:
        if not _ordinary(item) or item.bought <= 0:
            continue
        key = (item.list_id, item.ingredient_id)  # type: ignore[assignment]
        amount = _left(item, item.planned if planned is None else planned.get(key, ZERO))
        if amount > 0:
            left[key] = amount
    return left


def plan_carry(
    items: Collection[StoredShoppingItem],
    list_days: Mapping[UUID, date],
    planned: Mapping[RowKey, Decimal],
    fresh: Collection[UUID],
    today: date,
) -> dict[RowKey, Decimal]:
    """The fresh goods that go onto a later list as a `previouslyBought` row, per list and ingredient. The surplus of
    a list goes, in date order, onto the later lists that still need the same ingredient (their own need, less what
    they already bought or hold at home), never more than they need. Lists before today need nothing."""
    ordinary = {
        (item.list_id, item.ingredient_id): item for item in items if _ordinary(item)
    }  # at most one ordinary row per list and ingredient
    left = surplus(items, planned)
    carried: dict[RowKey, Decimal] = {}
    for (source, ingredient), amount in sorted(left.items(), key=lambda entry: (list_days[entry[0][0]], entry[0][1])):
        if ingredient not in fresh:
            continue
        for target, day in sorted(list_days.items(), key=lambda entry: (entry[1], entry[0])):
            if amount <= 0:
                break
            if day <= list_days[source] or day < today:
                continue
            row = ordinary.get((target, ingredient))
            need = planned.get((target, ingredient), ZERO)
            shown = need + (row.adjust + row.used - row.settled if row else ZERO)
            room = max(ZERO, min(need, shown)) - carried.get((target, ingredient), ZERO)
            if room <= 0:
                continue
            take = min(amount, room)
            carried[(target, ingredient)] = carried.get((target, ingredient), ZERO) + take
            amount -= take
    return carried


def _totals(standing: Standing, other: Standing | None = None) -> tuple[dict[UUID, Decimal], dict[UUID, Decimal]]:
    """What is left over per ingredient, and how much of it is carried on a later list. A row that `other` has and this
    standing no longer has (its list went with the plan that needed it) counts what is left of what was bought on it."""
    gone: Iterable[StoredShoppingItem] = ()
    if other is not None:
        here = {item.id for item in standing.items}
        gone = [item for item in other.items if item.id not in here]
    unused: dict[UUID, Decimal] = defaultdict(lambda: ZERO)
    carried: dict[UUID, Decimal] = defaultdict(lambda: ZERO)
    for (_, ingredient), amount in surplus(standing.items).items():
        unused[ingredient] += amount
    for item in gone:
        if _ordinary(item) and item.bought > 0:
            unused[item.ingredient_id] += _still_bought(item)  # type: ignore[index]
    for item in standing.items:
        if item.previously_bought and item.ingredient_id is not None:
            carried[item.ingredient_id] += item.planned
    return unused, carried


def unused_ingredients(standing: Standing) -> frozenset[UUID]:
    """The ingredients that were bought and that no list needs any more: what the re-roll prefers to use."""
    unused, carried = _totals(standing)
    return frozenset(i for i, amount in unused.items() if amount - carried.get(i, ZERO) > 0)


def _item(ingredient: UUID, amount: Decimal, names: Mapping[UUID, tuple[str, str | None]]) -> dict[str, object]:
    name, unit = names[ingredient]
    return {"ingredientId": ingredient, "name": name, "amount": float(amount), "unit": unit}


def unused_bought(before: Standing, after: Standing) -> dict[str, object] | None:
    """What the change from `before` to `after` left over, as the `UnusedBought` answer, or None when nothing bought is
    left over: the ingredients whose unused amount grew and that a dropped dinner uses (`items`), and the fresh goods
    that a later list now holds as a `previouslyBought` row (`mayGoStale`). Never all four arrays empty."""
    gone = list(before.dinners)
    new = list(after.dinners)
    for dinner in list(gone):
        if dinner in new:
            gone.remove(dinner)
            new.remove(dinner)
    dropped: list[tuple[date, UUID, frozenset[UUID]]] = []
    moved: list[tuple[UUID, date, date, frozenset[UUID]]] = []
    for day, recipe, ingredients in gone:
        target = next((entry for entry in new if entry[1] == recipe), None)
        if target is None:
            dropped.append((day, recipe, ingredients))
        else:
            new.remove(target)
            moved.append((recipe, day, target[0], ingredients))
    unused_before, carried_before = _totals(before)
    unused_after, carried_after = _totals(after, before)
    names: dict[UUID, tuple[str, str | None]] = {}
    for item in (*before.items, *after.items):
        if item.ingredient_id is not None and item.origin == RECIPE:
            names.setdefault(item.ingredient_id, (item.name, item.unit))
    used_by_dropped = frozenset().union(*(ingredients for _, _, ingredients in dropped))
    stale = {
        i: carried_after[i] - carried_before.get(i, ZERO)
        for i in carried_after
        if carried_after[i] - carried_before.get(i, ZERO) > 0 and i in names
    }
    items = {}
    for ingredient in unused_after:
        grown = (unused_after[ingredient] - carried_after.get(ingredient, ZERO)) - (
            unused_before.get(ingredient, ZERO) - carried_before.get(ingredient, ZERO)
        )
        if grown > 0 and ingredient in used_by_dropped and ingredient in names:
            items[ingredient] = grown
    if not items and not stale:
        return None
    listed = set(items) | set(stale)
    return {
        "droppedDinners": [
            {"date": day, "recipeId": recipe}
            for day, recipe, ingredients in sorted(dropped, key=lambda d: (d[0], d[1]))
            if ingredients & listed
        ],
        "items": [_item(i, amount, names) for i, amount in sorted(items.items(), key=lambda e: names[e[0]][0])],
        "movedDinners": [
            {"recipeId": recipe, "from": start, "to": end}
            for recipe, start, end, ingredients in sorted(moved, key=lambda m: (m[1], m[0]))
            if ingredients & set(stale)
        ],
        "mayGoStale": [_item(i, amount, names) for i, amount in sorted(stale.items(), key=lambda e: names[e[0]][0])],
    }
