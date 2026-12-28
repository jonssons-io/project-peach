"""What the days that don't cook a main eat, and which sides they have (#340). Plain code, no I/O.

A leftovers day eats an earlier day's dinner, and a freezer day eats ready-made meals. Each has sides of its own, stored
on the day: a side it eats as leftovers, which the cooking day makes for it too, or one it makes itself. The plan's
answers, the shopping, the packs, the thaw reminders and the calendar all read them from here, so they always agree.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from app.repositories.protocols import (
    DaySide,
    EventMeal,
    PlanDayFields,
    PlanDinnerFields,
    PreferredSideFields,
    StoredEvent,
)

# The events that leave a day without a dinner of its own to cook.
NOT_COOKING = {"noDinner", "needLeftovers"}


def has_own_dinner(day: PlanDayFields, kinds: Collection[str]) -> bool:
    """Whether the day shows a dinner of its own: it has one, and no event decides the day. A day that has none and
    isn't in `eating_days` either is a day without a dinner."""
    return day.dinner is not None and not set(kinds) & NOT_COOKING


def cooks(day: PlanDayFields, kinds: Collection[str]) -> bool:
    """Whether the day cooks a recipe of its own: a dinner of its own, whose recipe is still there."""
    return has_own_dinner(day, kinds) and day.dinner.recipe_id is not None


def may_eat_extra(kinds: Collection[str]) -> bool:
    """Whether a day with these events can be given leftovers without an event for them: one without events, or a day
    without cooking (#343), whose event only says what can be made there. A day that has them already keeps them with
    other events too (`planner_eaters`)."""
    return not kinds or ("noCooking" in kinds and set(kinds) <= {"noCooking", "moreServings"})


def days_events_eat(events: Iterable[StoredEvent]) -> frozenset[date]:
    """The days that events take leftovers from. Such a day has to cook, so no other day's leftovers go there (#457).
    An event can be up to FRIDGE_DAYS after its source, so those after a plan's last day count for its days too."""
    return frozenset(event.source_day for event in events if event.source_day is not None)


def planner_eaters(days: Sequence[PlanDayFields], events: Sequence[StoredEvent]) -> dict[date, list[PlanDayFields]]:
    """The leftovers days the planner made, by the cooking day each eats from (#70). A link counts only while its
    cooking day cooks a recipe of its own and no event decides the day itself (`NOT_COOKING`; the others leave a day
    what it has, #373): a cooking day that was emptied has nothing to eat."""
    kinds: dict[date, set[str]] = defaultdict(set)
    for event in events:
        kinds[event.day].add(event.kind)
    stored = {day.day: day for day in days}
    eaters: dict[date, list[PlanDayFields]] = defaultdict(list)
    for day in days:
        if day.leftovers_of is None or day.leftovers_servings is None or kinds[day.day] & NOT_COOKING:
            continue
        source = stored.get(day.leftovers_of)
        if source is not None and cooks(source, kinds[source.day]):
            eaters[source.day].append(day)
    return eaters


@dataclass(frozen=True)
class Eating:
    """What a leftovers day or a freezer day eats.

    `cooking_day` is the day it eats leftovers from, None on a freezer day, whose `meals` it eats. `recipe_id` is the
    main it eats (the first meal's on a freezer day): None only for a past day whose recipe was deleted. `by_planner`
    is a freezer day whose meals the planner picked, not an event.
    """

    day: PlanDayFields
    recipe_id: UUID | None
    recipe_name: str
    servings: int
    cooking_day: PlanDayFields | None = None
    meals: tuple[EventMeal, ...] = ()
    by_planner: bool = False

    @property
    def cooked(self) -> tuple[PreferredSideFields, ...]:
        """The sides the cooking day has now."""
        if self.cooking_day is None or self.cooking_day.dinner is None:
            return ()
        return self.cooking_day.dinner.sides

    @property
    def picked(self) -> bool:
        """Whether the day's stored sides were picked for what it eats now."""
        return self.recipe_id is not None and self.day.sides_recipe_id == self.recipe_id

    @property
    def sides(self) -> tuple[DaySide, ...]:
        """The sides the day has. One stored as leftovers is there only while the cooking day has it."""
        if not self.picked:
            return ()
        cooked = self.cooked
        return tuple(side for side in self.day.sides if not side.leftovers or side.side in cooked)

    @property
    def made(self) -> tuple[PreferredSideFields, ...]:
        """The sides the day makes itself."""
        return tuple(side.side for side in self.sides if not side.leftovers)


def eating_days(
    days: Sequence[PlanDayFields], events: Sequence[StoredEvent], others: Iterable[PlanDayFields] = ()
) -> dict[date, Eating]:
    """What each leftovers day and freezer day among `days`, a plan's days, eats: by its event, and otherwise as the
    planner made it. A leftovers day eats from a day of its own plan, or of `others` when its plan doesn't have the
    date. A day that eats nothing (its cooking day has no dinner, its meals are gone) isn't here."""
    by_day: dict[date, dict[str, StoredEvent]] = defaultdict(dict)
    for event in events:
        by_day[event.day][event.kind] = event
    stored = {day.day: day for day in [*others, *days]}
    eating: dict[date, Eating] = {}

    def from_day(day: PlanDayFields, source: PlanDayFields | None) -> None:
        if source is None or source.dinner is None or day.leftovers_servings is None:
            return
        eating[day.day] = Eating(
            day=day,
            recipe_id=source.dinner.recipe_id,
            recipe_name=source.dinner.recipe_name,
            servings=day.leftovers_servings,
            cooking_day=source,
        )

    def from_freezer(day: PlanDayFields, meals: Sequence[EventMeal], *, by_planner: bool = False) -> None:
        if meals:
            eating[day.day] = Eating(
                day=day,
                recipe_id=meals[0].recipe_id,
                recipe_name=meals[0].recipe_name,
                servings=sum(meal.servings for meal in meals),
                meals=tuple(meals),
                by_planner=by_planner,
            )

    for day in days:
        kinds = by_day[day.day]
        leftovers = kinds.get("needLeftovers")
        if "noDinner" in kinds:
            continue
        if leftovers is not None and leftovers.source_day is None:
            from_freezer(day, leftovers.meals)
        elif leftovers is not None:
            from_day(day, stored.get(leftovers.source_day))
        elif day.dinner is None:
            # The ready-made meals the planner gave the day (#239).
            from_freezer(day, day.meals, by_planner=True)
    for source, eaters in planner_eaters(days, events).items():
        for day in eaters:
            from_day(day, stored[source])
    return eating


def side_servings_made(dinner: PlanDinnerFields, eaters: Iterable[Eating]) -> dict[PreferredSideFields, int]:
    """The servings (of the main) that a cooking day makes each of its sides for: its own, and those of each leftovers
    day in `eaters` that eats the side as leftovers. The extra that goes to the freezer is the main's only, except on a
    dinner planned before that rule (`sides_for_freezer`)."""
    own = dinner.servings + ((dinner.extra_freezer_servings or 0) if dinner.sides_for_freezer else 0)
    made = dict.fromkeys(dinner.sides, own)
    for eating in eaters:
        for side in eating.sides:
            if side.leftovers and side.side in made:
                made[side.side] += eating.servings
    return made
