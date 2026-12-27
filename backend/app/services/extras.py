"""Extra servings: where a cooking day's extra goes, and how it follows a pack (#70). Plain code, no I/O.

A dinner can cook more than it eats: for a leftovers day within the fridge window after it, or as a box for the freezer.
A pack can also give more or fewer servings than the dinner needs: that changes its extra, never its own servings
(#406). `settle` works both out for one dinner, the same way wherever a dinner is placed: when the planner proposes a
day, and for a re-roll and a picked recipe.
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

    `own` is its own servings, always the ones asked for. `fixed` is what the leftovers days of events eat from it, and
    `extra` where its extra goes.
    """

    own: int
    fixed: int
    extra: Extra

    @property
    def total(self) -> int:
        """The servings the dinner is cooked at: what its packs and its coverage are worked out for."""
        return self.own + self.fixed + self.extra.servings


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

    A bigger pack's surplus goes to the extra. With no extra, a leftover-friendly recipe gets a leftovers day, or the
    freezer when it is freezable. Otherwise it has nowhere to go, and neither has one that would make a freezer box too
    big (`MEAL_MAX`): then nothing changes, and the pack is too big for the dinner, which leaves it in the freezer
    (`Need.too_big`, #411). A recipe that isn't leftover friendly sends nothing to the freezer either. A smaller pack's
    shortfall comes off the extra, and what is left of it is bought. A pack never changes the dinner's own servings
    (#406).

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
        return Settled(own, fixed, choice)
    if pack > before:
        surplus = pack - before
        if choice.use == NONE and fixed == 0 and leftover_friendly:
            if free:
                choice = Extra(DAY, 0, free[0])
            elif freezable:
                choice = Extra(FREEZER, 0)
        saved = choice.servings + surplus
        if choice.use == NONE or (choice.use == FREEZER and saved > MEAL_MAX):
            return Settled(own, fixed, choice if choice.servings else NO_EXTRA)
        return Settled(own, fixed, replace(choice, servings=saved))
    cut = min(before - pack, choice.servings - needed)
    choice = replace(choice, servings=choice.servings - cut)
    return Settled(own, fixed, choice if choice.servings else NO_EXTRA)
