"""Extra servings: where a cooking day's extra goes, and how it follows a pack (#70). Plain code, no I/O.

A dinner can cook more than it eats: for a leftovers day within the fridge window after it, or as a box for the freezer.
The main protein's pack can also give more or fewer servings than the dinner needs: that can change its extra, within
limits (#442), and never its own servings (#406). `settle` works both out for one dinner, the same way wherever a dinner
is placed: when the planner proposes a day, and for a re-roll and a picked recipe.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date

from app.services.packs import PackOffer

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
    """Where a dinner's extra servings go: a leftovers day (`day` is its date), the freezer, or nowhere. `servings` are
    the leftovers day's or the box's, and `beside` those of a box next to the leftovers day."""

    use: str = NONE
    servings: int = 0
    day: date | None = None
    beside: int = 0

    @property
    def total(self) -> int:
        return self.servings + self.beside

    @property
    def freezer_servings(self) -> int | None:
        """The box, next to a leftovers day or alone. None without one."""
        return (self.servings if self.use == FREEZER else self.beside) or None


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
        return self.own + self.fixed + self.extra.total


def settle(
    *,
    leftover_friendly: bool,
    freezable: bool,
    own: int,
    fixed: int,
    day_servings: int,
    make_leftovers: bool,
    free: Sequence[date],
    fit: Callable[[int], PackOffer | None],
    feeds: Extra = NO_EXTRA,
) -> Settled:
    """The extra a dinner gets and the servings it ends up with.

    `own` is the day's own servings and `fixed` the servings that leftovers days of events already eat from it: with
    those the event decides the day, and it gets no extra of its own. A leftover-friendly recipe gets an extra when
    `make_leftovers` is on: the freezer for a freezable recipe, otherwise the first of the `free` days (in date order,
    each eating `day_servings`, the household's standard servings), and otherwise none. `fit(servings)` is the main
    protein's pack for a dinner cooked at `servings`, when it differs from the need beyond the pack tolerance, and
    otherwise None (`pack_offer`).

    The pack can only change the extra like this (#442):
    - A leftovers day always has its standard servings: no pack makes it bigger or smaller. What a small pack lacks is
      bought.
    - A dinner without an extra gets a leftovers day when the pack is enough for the dinner and that whole day.
    - What a pack beyond the tolerance then leaves, next to a leftovers day or without one, goes to the freezer: at most
      one extra dinner (`day_servings`). It needs a freezable recipe.
    - A freezer box that is proposed grows by the surplus, to at most one extra dinner. One proposed at that or more (a
      day with more servings) keeps its size. A smaller pack's shortfall comes off it.

    When the pack is still too big for everything the dinner then has, it changes nothing: the extra stays as proposed,
    and the pack in the freezer (`Need.too_big`, #411).

    `feeds` is a day without cooking (#343) that can eat this dinner's leftovers, with that day's servings. It gets them
    before anything else, whatever `make_leftovers` says.
    """
    choice = NO_EXTRA
    if leftover_friendly and fixed == 0 and feeds.use == DAY:
        choice = feeds
    elif leftover_friendly and fixed == 0 and make_leftovers:
        if freezable:
            choice = Extra(FREEZER, min(own, MEAL_MAX))
        elif free:
            choice = Extra(DAY, day_servings, free[0])
    before = own + fixed + choice.servings
    offer = fit(before) if leftover_friendly and fixed == 0 else None
    if offer is not None:
        choice = _follow(offer, choice, before, freezable=freezable, day_servings=day_servings, free=free)
    return Settled(own, fixed, choice)


def _follow(
    offer: PackOffer, choice: Extra, before: int, *, freezable: bool, day_servings: int, free: Sequence[date]
) -> Extra:
    """The extra once it has followed the pack: `choice` is the one proposed, and `before` the servings with it."""
    surplus = offer.servings - before
    if surplus <= 0:
        if choice.use != FREEZER:
            return choice
        left = choice.servings + surplus
        return Extra(FREEZER, left) if left > 0 else NO_EXTRA
    followed = choice
    if choice.use == NONE and free and surplus >= day_servings:
        followed = Extra(DAY, day_servings, free[0])
        before += day_servings
        surplus -= day_servings
    if offer.too_big_at(before) and freezable:
        room = min(day_servings, MEAL_MAX) - (choice.servings if choice.use == FREEZER else 0)
        saved = max(0, min(surplus, room))
        before += saved
        if followed.use == DAY:
            followed = replace(followed, beside=saved)
        elif saved:
            followed = Extra(FREEZER, followed.servings + saved)
    return choice if offer.too_big_at(before) else followed
