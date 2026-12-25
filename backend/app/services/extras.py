"""Extra servings: where a cooking day's extra goes, and how its servings follow a pack (#70). Plain code, no I/O.

A dinner can cook more than it eats: for a leftovers day within the fridge window after it, or as a box for the freezer.
A pack can also give it more or fewer servings than it needs. `settle` works both out for one dinner, the same way
wherever a dinner is placed: when the planner proposes a day, and for a re-roll and a picked recipe.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date

# Leftovers keep 2 days in the fridge: the day that eats them is at most this many days after the cooking day, and a
# leftovers condition's source day at most this many days before it.
FRIDGE_DAYS = 2
# A ready-made meal holds at most this many servings (MealServings).
MEAL_MAX = 50

DAY = "day"
FREEZER = "freezer"
NONE = "none"


@dataclass(frozen=True)
class Extra:
    """Where a dinner's extra servings go: a leftovers day (`day` is its date), the freezer, or nowhere."""

    use: str = NONE
    servings: int = 0
    day: date | None = None


NO_EXTRA = Extra()


@dataclass(frozen=True)
class Settled:
    """A dinner's servings once its extra and its pack are settled.

    `own` is its own servings, smaller than asked when a small pack cut into them. `extra` is where its extra goes.
    `before` is the servings the packs were chosen for: own, the leftovers days of events and the extra, before the
    pack adjusted them. `stranded` says an oversized pack left servings with nowhere to go, so they became `own`.
    """

    own: int
    extra: Extra
    before: int
    stranded: bool = False

    def total(self, fixed: int) -> int:
        """The servings the dinner is cooked at, with the `fixed` servings that events' leftovers days eat."""
        return self.own + fixed + self.extra.servings


def settle(
    *,
    leftover_friendly: bool,
    freezable: bool,
    own: int,
    fixed: int,
    day_servings: int,
    make_leftovers: bool,
    free: Sequence[date],
    fit: Callable[[int], int | None],
    feeds: Extra = NO_EXTRA,
) -> Settled:
    """The extra a dinner gets and the servings it ends up with.

    `own` is the day's own servings and `fixed` the servings that leftovers days of events already eat from it: with
    those the event decides the day, and it gets no extra of its own. A leftover-friendly recipe gets an extra when
    `make_leftovers` is on: the freezer for a freezable recipe, otherwise the first of the `free` days (in date order,
    each eating `day_servings`), and otherwise none. `fit(servings)` is the servings the packs give for a dinner cooked
    at `servings`, when that differs beyond the pack tolerance, and otherwise None.

    A bigger pack's surplus goes to the extra. With no extra, a leftover-friendly recipe gets a leftovers day, or
    the freezer when it is freezable, and otherwise (not leftover friendly) the surplus is the dinner's own servings
    (`stranded`): a recipe that isn't leftover friendly sends nothing to the freezer either. A smaller pack's
    shortfall comes off the extra first, then off the dinner's own servings, never below 1.

    `feeds` is a day without cooking (#343) that can eat this dinner's leftovers, with that day's servings. It gets them
    before anything else, whatever `make_leftovers` says, and a small pack never takes from it.
    """
    choice = NO_EXTRA
    needed = 0
    if leftover_friendly and fixed == 0 and feeds.use == DAY:
        choice, needed = feeds, feeds.servings
    elif leftover_friendly and fixed == 0 and make_leftovers:
        if freezable:
            choice = Extra(FREEZER, min(own, MEAL_MAX))
        elif free:
            choice = Extra(DAY, day_servings, free[0])
    before = own + fixed + choice.servings
    pack = fit(before)
    if pack is None or pack == before:
        return Settled(own, choice, before)
    if pack > before:
        surplus = pack - before
        match choice.use:
            case "day":
                choice = replace(choice, servings=choice.servings + surplus)
            case "freezer":
                choice = replace(choice, servings=min(MEAL_MAX, choice.servings + surplus))
            case _ if fixed == 0 and leftover_friendly and free:
                choice = Extra(DAY, surplus, free[0])
            case _ if fixed == 0 and leftover_friendly and freezable:
                choice = Extra(FREEZER, min(MEAL_MAX, surplus))
            case _:
                return Settled(own + surplus, choice, before, stranded=True)
        return Settled(own, choice, before)
    short = before - pack
    cut = min(short, choice.servings - needed)
    short -= cut
    choice = replace(choice, servings=choice.servings - cut)
    if choice.servings == 0:
        choice = NO_EXTRA
    return Settled(max(1, own - short), choice, before)
