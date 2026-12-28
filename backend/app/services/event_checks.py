"""Which events a day can have: the checks that `createEvent` and `updateEvent` refuse by, and that the reads list by
(#434). Plain code, no I/O.

Each check answers a `Refusal`, or None when it has nothing against the event. The event service raises them, and a read
lists exactly the choices that get None, so what is listed and what is refused can't differ. Never write a check a
second time (as in by_hand.py). They know the day and the household's events and boxes but no plan, so they hold for a
day outside a plan too.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from app.problems import ProblemCode
from app.repositories.protocols import EventFields, StoredEvent
from app.services.by_hand import Refusal
from app.services.extras import FRIDGE_DAYS

LABELS = {
    "moreServings": "more servings",
    "limitedTime": "limited time",
    "needLeftovers": "need leftovers",
    "special": "special",
    "noDinner": "no dinner",
    "noCooking": "no cooking",
}
# The kinds each kind can share a day with. Freezer leftovers and more servings are refused on their own
# (`day_refusal`).
COMBINES = {
    "moreServings": {"limitedTime", "needLeftovers", "special", "noCooking"},
    "limitedTime": {"moreServings", "special"},
    "needLeftovers": {"moreServings", "noCooking"},
    "special": {"moreServings", "limitedTime"},
    "noDinner": set(),
    "noCooking": {"moreServings", "needLeftovers"},
}
# The kinds that keep another day's event from taking leftovers from the day. A noCooking day rarely cooks anything.
NO_SOURCE = {"noDinner", "needLeftovers", "noCooking"}


@dataclass(frozen=True)
class DayRefusal(Refusal):
    """Why a day can't have an event because of another one: a `409`, with the event in the way."""

    event: StoredEvent | None = None


def dates_refusal(fields: EventFields, today: date) -> Refusal | None:
    """422 for a day before today, or a leftovers source day outside the fridge window."""
    if fields.day < today:
        return Refusal(f"date is before today ({today.isoformat()}).")
    if fields.source_day is not None:
        if fields.source_day < today:
            return Refusal(f"source.date is before today ({today.isoformat()}).")
        if fields.source_day >= fields.day:
            return Refusal("source.date must be before date.")
        if (fields.day - fields.source_day).days > FRIDGE_DAYS:
            return Refusal(f"source.date must be at most {FRIDGE_DAYS} days before date.")
    return None


def day_refusal(fields: EventFields, nearby: Sequence[StoredEvent]) -> DayRefusal | None:
    """409 when the day can't take the event, whichever meals it eats. `nearby` is every other event on the day and
    within `FRIDGE_DAYS` of it, without the one that is being changed."""
    day = fields.day.isoformat()
    same_day = [event for event in nearby if event.day == fields.day]
    if (taken := next((event for event in same_day if event.kind == fields.kind), None)) is not None:
        return DayRefusal(f"{day} already has a {LABELS[fields.kind]} event.", ProblemCode.EVENT_KIND_TAKEN, taken)
    for event in same_day:
        if event.kind not in COMBINES[fields.kind]:
            return DayRefusal(
                f"A {LABELS[fields.kind]} event can't share {day} with its {LABELS[event.kind]} event.",
                ProblemCode.EVENT_KINDS_CLASH,
                event,
            )
        freezer_leftovers = (fields.kind == "needLeftovers" and fields.source_day is None) or event.from_freezer
        if freezer_leftovers and {fields.kind, event.kind} == {"needLeftovers", "moreServings"}:
            return DayRefusal(
                f"{day} eats ready-made meals from the freezer, whose servings are the day's, "
                "so it can't have more servings.",
                ProblemCode.EVENT_KINDS_CLASH,
                event,
            )
    if fields.kind in NO_SOURCE:
        user = next((event for event in nearby if event.source_day == fields.day), None)
        if user is not None:
            return DayRefusal(
                f"{user.day.isoformat()} eats leftovers from {day}, so that day must cook.",
                ProblemCode.LEFTOVERS_SOURCE_IN_USE,
                user,
            )
    if fields.source_day is not None:
        blocker = next((event for event in nearby if event.day == fields.source_day and event.kind in NO_SOURCE), None)
        if blocker is not None:
            return DayRefusal(
                f"{fields.source_day.isoformat()} doesn't cook: it has a {LABELS[blocker.kind]} event.",
                ProblemCode.LEFTOVERS_SOURCE_NOT_COOKING,
                blocker,
            )
    return None


def boxes_refusal(
    day: date, meal_ids: Sequence[UUID], found: Collection[UUID], planned: Mapping[UUID, date]
) -> Refusal | None:
    """422 unless `day` can eat the meals once they are free. `found` is those that are in the household's freezer or
    planned, and `planned` the day that makes each planned one: only a later day can eat it."""
    if len(set(meal_ids)) != len(meal_ids):
        return Refusal("source.mealIds has a meal twice.")
    if missing := [meal_id for meal_id in meal_ids if meal_id not in found]:
        return Refusal(f"source.mealIds has a meal that isn't in the household's freezer: {missing[0]}.")
    if early := next((meal_id for meal_id in meal_ids if meal_id in planned and day <= planned[meal_id]), None):
        return Refusal(
            f"source.mealIds has a planned box that is made on {planned[early].isoformat()}, "
            f"so it can only be eaten on a later day than that: {early}."
        )
    return None


def reserved_refusal(
    meal_ids: Sequence[UUID], by_event: Mapping[UUID, StoredEvent], by_planner: Collection[UUID]
) -> Refusal | None:
    """409 when another day has reserved one of the meals: `by_event`, without the event that is being changed, or
    `by_planner` (#239), without the event's own day, which lets go of its meals to the event."""
    if (meal_id := next((meal_id for meal_id in meal_ids if meal_id in by_event), None)) is not None:
        return Refusal(
            f"Ready-made meal {meal_id} is already reserved for {by_event[meal_id].day.isoformat()}.",
            ProblemCode.MEAL_RESERVED,
        )
    if (meal_id := next((meal_id for meal_id in meal_ids if meal_id in by_planner), None)) is not None:
        return Refusal(
            f"Ready-made meal {meal_id} is already reserved for a day the planner gave it to.",
            ProblemCode.MEAL_RESERVED,
        )
    return None
