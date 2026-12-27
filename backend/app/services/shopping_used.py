"""What is used up of what the lists settled (#395): pure functions, no database.

What was bought or found at home (`settled`) stays with its row, and `used` is the part of it that is gone:

- **Eaten.** A list stores what each day needed of it at its last rebuild, less what the freezer covered (`needs`).
  Once a day has passed, the next rebuild takes what it needed from what the list has, and stores the days that are
  left: a day counts once, however many rebuilds come after it and however late they come.
- **In the freezer.** A pack a rebuild hasn't counted yet takes what it covers from what the dinner's own list has, and
  what stays free in it from what is left over on any list.

Neither takes more than a row has, so a dinner nothing was bought for uses up nothing. What was bought goes to the
earliest dinner first.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal
from fractions import Fraction
from uuid import UUID

from app.repositories.protocols import StoredShoppingItem, StoredShoppingList
from app.services.shopping_leftovers import surplus
from app.services.sides import rounded

ZERO = Decimal(0)
SIDE = "side"
SIDE_MARK = ":side"

# An ingredient, and whether it is a plain side without an amount (which counts 1 per dinner).
Line = tuple[UUID, bool]
DayNeeds = Mapping[Line, Mapping[date, Fraction]]
RowKey = tuple[UUID, UUID]  # list id, ingredient id


def dump_needs(needs: DayNeeds) -> dict[str, dict[str, str]]:
    """The needs as `shopping_lists.needs` stores them: exact, so that adding days up later rounds as the list did."""
    return {
        f"{ingredient}{SIDE_MARK if plain else ''}": {day.isoformat(): str(amount) for day, amount in days.items()}
        for (ingredient, plain), days in needs.items()
        if days
    }


def load_needs(stored: Mapping[str, Mapping[str, str]]) -> dict[Line, dict[date, Fraction]]:
    return {
        (UUID(key.removesuffix(SIDE_MARK)), key.endswith(SIDE_MARK)): {
            date.fromisoformat(day): Fraction(amount) for day, amount in days.items()
        }
        for key, days in stored.items()
    }


def eaten(needs: DayNeeds, today: date) -> dict[Line, Decimal]:
    """What the days before `today` needed, as the difference it makes to the list's rounded amount."""
    gone: dict[Line, Decimal] = {}
    for line, days in needs.items():
        left = sum((amount for day, amount in days.items() if day >= today), Fraction(0))
        passed = rounded(sum(days.values(), Fraction(0))) - rounded(left)
        if passed > 0:
            gone[line] = passed
    return gone


def _has(row: StoredShoppingItem) -> Decimal:
    """What the row still has to give: settled, or moved to another list (which then buys it), and not used up."""
    return max(ZERO, row.settled + max(ZERO, -row.adjust) - row.used)


def use_up(
    rows: Iterable[StoredShoppingItem],
    lists: Sequence[StoredShoppingList],
    *,
    past: Mapping[UUID, DayNeeds],
    frozen: Mapping[RowKey, Decimal],
    spare: Mapping[UUID, Decimal],
    planned: Mapping[RowKey, Decimal],
    today: date,
) -> list[StoredShoppingItem]:
    """The rows with `used` as it is now. `lists` are as stored by the last rebuild; `past` is what the passed days of
    a list without stored needs took. `frozen` is what the new packs took off each list's need, `spare` what stays free
    in them, and `planned` what each list needs now."""
    current = {row.id: row for row in rows}
    days = {stored.id: stored.shopping_day for stored in lists}
    ordinary: dict[RowKey, UUID] = {}
    plain: dict[RowKey, UUID] = {}
    carried: dict[RowKey, UUID] = {}
    for row in sorted(current.values(), key=lambda row: row.id):
        if row.ingredient_id is None:
            continue
        kind = plain if row.origin == SIDE else carried if row.previously_bought else ordinary
        kind.setdefault((row.list_id, row.ingredient_id), row.id)

    def take(row_id: UUID | None, amount: Decimal) -> Decimal:
        """Use up to `amount` of what the row has. What was used."""
        if row_id is None:
            return ZERO
        row = current[row_id]
        used = min(amount, _has(row))
        if used > 0:
            current[row_id] = replace(row, used=row.used + used)
        return max(ZERO, used)

    # What was left over on each list for the later ones, as the last rebuild carried it.
    left_over = surplus(current.values())

    for stored in sorted(lists, key=lambda stored: (stored.shopping_day, stored.id)):
        first = stored.needs is None
        needs = past.get(stored.id, {}) if stored.needs is None else load_needs(stored.needs)
        for (ingredient, is_plain), amount in eaten(needs, today).items():
            key = (stored.id, ingredient)
            if is_plain:
                take(plain.get(key), amount)
                continue
            rest = amount
            if not first and (row_id := carried.get(key)) is not None:
                # The goods from the earlier shop go first: from the row that carries them, and from the list they
                # were bought on, so they aren't carried again.
                old = min(rest, current[row_id].planned)
                take(row_id, old)
                rest -= old
                for source in sorted(
                    (k for k in left_over if k[1] == ingredient and days[k[0]] < stored.shopping_day),
                    key=lambda k: (days[k[0]], k[0]),
                ):
                    part = min(old, left_over[source])
                    take(ordinary[source], part)
                    left_over[source] -= part
                    old -= part
            take(ordinary.get(key), rest)

    free = dict(spare)
    for (list_id, ingredient), amount in frozen.items():
        rest = amount - take(ordinary.get((list_id, ingredient)), amount)
        free[ingredient] = free.get(ingredient, ZERO) + rest
    for (list_id, ingredient), row_id in sorted(ordinary.items(), key=lambda entry: (days[entry[0][0]], entry[0][0])):
        if free.get(ingredient, ZERO) <= 0:
            continue
        row = current[row_id]
        need = planned.get((list_id, ingredient), ZERO) + max(ZERO, row.adjust)
        free[ingredient] -= take(row_id, min(free[ingredient], max(ZERO, _has(row) - need)))
    return list(current.values())
