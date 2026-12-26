"""Event service — events on the household's days, and the rules for which events a day can have.

Every change locks the household's plans first (`PlanRepository.lock_plans`), as plan changes do. That serialises event
changes per household, so the rules that span several events (which kinds share a day, a leftovers source day must
cook, a meal is reserved once) hold, and the plan days that follow the change (`PlanService.follow_events`: a dinner
stays unless the event makes another one necessary, #373) are written in the same transaction.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import date, timedelta
from uuid import UUID

from app.generated.models import (
    LeftoversFromDay,
    PlanEvent,
    PlanEventInput,
    ProblemCode,
    UnusedBought,
)
from app.repositories.protocols import (
    EventFields,
    EventRepositoryProtocol,
    FreezerMealRepositoryProtocol,
    PlanRepositoryProtocol,
    RecipeRepositoryProtocol,
    StoredEvent,
)
from app.services.calendar_trigger import CalendarSyncTriggerProtocol, NoCalendarSync
from app.services.errors import conflict, not_found, unprocessable
from app.services.extras import FRIDGE_DAYS
from app.services.household import Household
from app.services.plans import PlanService

NOT_FOUND = "Event not found."
MAX_LIST_DAYS = 366

LABELS = {
    "moreServings": "more servings",
    "limitedTime": "limited time",
    "needLeftovers": "need leftovers",
    "special": "special",
    "noDinner": "no dinner",
    "noCooking": "no cooking",
}
# The kinds each kind can share a day with. Freezer leftovers and more servings are refused on their own (`_check_day`).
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


def to_model(event: StoredEvent) -> PlanEvent:
    body: dict = {"id": event.id, "date": event.day, "kind": event.kind, "note": event.note}
    match event.kind:
        case "moreServings":
            body["servings"] = event.servings
        case "limitedTime":
            body["maxMinutes"] = event.max_minutes
        case "special":
            body["tag"] = event.tag
        case "needLeftovers":
            body["source"] = (
                {"from": "freezer", "mealIds": list(event.meal_ids)}
                if event.source_day is None
                else {"from": "day", "date": event.source_day}
            )
    return PlanEvent.model_validate(body)


def _fields(body: PlanEventInput) -> EventFields:
    """The event as stored. The body's note and tag are already trimmed (app.request_bodies); a blank note is null."""
    event = body.root
    fields = EventFields(day=event.date, kind=event.kind, note=event.note or None)
    match event.kind:
        case "moreServings":
            return replace(fields, servings=event.servings)
        case "limitedTime":
            return replace(fields, max_minutes=event.max_minutes)
        case "special":
            return replace(fields, tag=event.tag)
        case "needLeftovers":
            source = event.source
            if isinstance(source, LeftoversFromDay):
                return replace(fields, source_day=source.date)
            return replace(fields, meal_ids=tuple(source.meal_ids))
    return fields


class EventService:
    def __init__(
        self,
        event_repo: EventRepositoryProtocol,
        plan_repo: PlanRepositoryProtocol,
        recipe_repo: RecipeRepositoryProtocol,
        freezer_meal_repo: FreezerMealRepositoryProtocol,
        plan_service: PlanService,
        *,
        calendar_sync: CalendarSyncTriggerProtocol | None = None,
    ) -> None:
        self._events = event_repo
        self._plans = plan_repo
        self._recipes = recipe_repo
        self._meals = freezer_meal_repo
        self._plan_service = plan_service
        # An event can change its day's dinner, so every change wakes the calendar sync (#82).
        self._calendar_sync = calendar_sync or NoCalendarSync()

    async def watched[T](self, household_id: str, change: Callable[[], Awaitable[T]]) -> tuple[T, UnusedBought | None]:
        """`change`, and what it left of what was bought (#80): the plan service's `watched`, which reads the lists
        before and after the change in its transaction."""
        return await self._plan_service.watched(household_id, change)

    async def list(self, household: Household, first_day: date, last_day: date) -> list[PlanEvent]:
        if last_day < first_day:
            raise unprocessable("to is before from.")
        if (last_day - first_day).days + 1 > MAX_LIST_DAYS:
            raise unprocessable(f"The period is at most {MAX_LIST_DAYS} days.")
        return [to_model(event) for event in await self._events.list_between(household.id, first_day, last_day)]

    async def create(self, household: Household, body: PlanEventInput) -> PlanEvent:
        fields = _fields(body)
        today = await self._plans.today()
        _check_dates(fields, today)
        await self._plans.lock_plans(household.id)
        await self._check_references(household, fields)
        await self._check_day(household, fields, except_id=None)
        before = await self._events.list_between(household.id, fields.day, fields.day)
        stored = await self._events.create(household.id, fields)
        await self._plan_service.follow_events(household.id, {fields.day}, before)
        self._calendar_sync.wake(household.id)
        return to_model(stored)

    async def update(self, household: Household, event_id: UUID, body: PlanEventInput) -> PlanEvent:
        fields = _fields(body)
        today = await self._plans.today()
        await self._plans.lock_plans(household.id)
        current = await self._events.get(household.id, event_id)
        if current is None:
            raise not_found(NOT_FOUND)
        if current.day < today:
            raise unprocessable(f"The event is on {current.day.isoformat()}, before today, so it can't be changed.")
        _check_dates(fields, today)
        await self._check_references(household, fields)
        await self._check_day(household, fields, except_id=event_id)
        days = {current.day, fields.day}
        before = await self._events.list_between(household.id, min(days), max(days))
        stored = await self._events.update(household.id, event_id, fields)
        if stored is None:
            raise AssertionError("The event to update is gone, although the household's plans were locked.")
        if replace(fields, note=None) != replace(_as_fields(current), note=None):
            await self._plan_service.follow_events(household.id, days, before)
        self._calendar_sync.wake(household.id)
        return to_model(stored)

    async def delete(self, household: Household, event_id: UUID) -> None:
        today = await self._plans.today()
        await self._plans.lock_plans(household.id)
        current = await self._events.get(household.id, event_id)
        if current is None:
            raise not_found(NOT_FOUND)
        if current.day < today:
            raise unprocessable(f"The event is on {current.day.isoformat()}, before today, so it can't be removed.")
        before = await self._events.list_between(household.id, current.day, current.day)
        if not await self._events.delete(household.id, event_id):
            raise AssertionError("The event to delete is gone, although the household's plans were locked.")
        await self._plan_service.follow_events(household.id, {current.day}, before)
        self._calendar_sync.wake(household.id)

    async def _check_references(self, household: Household, fields: EventFields) -> None:
        """422 unless the special tag is on one of the household's recipes and the meals are in its freezer. The meals
        are locked FOR SHARE, so they stay until the event that reserves them is saved."""
        if fields.kind == "special" and not await self._recipes.has_special_tag(household.id, fields.tag or ""):
            raise unprocessable(f"tag is not a special tag on any of the household's recipes: {fields.tag}.")
        if fields.meal_ids:
            if len(set(fields.meal_ids)) != len(fields.meal_ids):
                raise unprocessable("source.mealIds has a meal twice.")
            found = await self._meals.lock_for_reserving(household.id, fields.meal_ids)
            if missing := [meal_id for meal_id in fields.meal_ids if meal_id not in found]:
                raise unprocessable(f"source.mealIds has a meal that isn't in the household's freezer: {missing[0]}.")
            # A planned box is made on its cooking day, so only a later day can eat it.
            planned = await self._meals.planned_from_of(household.id, fields.meal_ids)
            if early := next((meal_id for meal_id, made in planned.items() if fields.day <= made), None):
                raise unprocessable(
                    f"source.mealIds has a planned box that is made on {planned[early].isoformat()}, "
                    f"so it can only be eaten on a later day than that: {early}."
                )

    async def _check_day(self, household: Household, fields: EventFields, *, except_id: UUID | None) -> None:
        """409 when the day can't take the event, looking at every other event (`except_id` is the one changed)."""
        nearby = [
            event
            for event in await self._events.list_between(
                household.id, fields.day - timedelta(days=FRIDGE_DAYS), fields.day + timedelta(days=FRIDGE_DAYS)
            )
            if event.id != except_id
        ]
        same_day = [event for event in nearby if event.day == fields.day]
        if any(event.kind == fields.kind for event in same_day):
            raise conflict(
                f"{fields.day.isoformat()} already has a {LABELS[fields.kind]} event.",
                code=ProblemCode.EVENT_KIND_TAKEN,
            )
        for event in same_day:
            if event.kind not in COMBINES[fields.kind]:
                raise conflict(
                    f"A {LABELS[fields.kind]} event can't share {fields.day.isoformat()} with its "
                    f"{LABELS[event.kind]} event.",
                    code=ProblemCode.EVENT_KINDS_CLASH,
                )
            freezer_leftovers = (fields.kind == "needLeftovers" and fields.source_day is None) or event.from_freezer
            if freezer_leftovers and {fields.kind, event.kind} == {"needLeftovers", "moreServings"}:
                raise conflict(
                    f"{fields.day.isoformat()} eats ready-made meals from the freezer, whose servings are the day's, "
                    "so it can't have more servings.",
                    code=ProblemCode.EVENT_KINDS_CLASH,
                )
        if fields.kind in NO_SOURCE:
            user = next((event for event in nearby if event.source_day == fields.day), None)
            if user is not None:
                raise conflict(
                    f"{user.day.isoformat()} eats leftovers from {fields.day.isoformat()}, so that day must cook.",
                    code=ProblemCode.LEFTOVERS_SOURCE_IN_USE,
                )
        if fields.source_day is not None:
            blocker = next(
                (event for event in nearby if event.day == fields.source_day and event.kind in NO_SOURCE), None
            )
            if blocker is not None:
                raise conflict(
                    f"{fields.source_day.isoformat()} doesn't cook: it has a {LABELS[blocker.kind]} event.",
                    code=ProblemCode.LEFTOVERS_SOURCE_NOT_COOKING,
                )
        if fields.meal_ids:
            reserved = {
                meal_id: event
                for meal_id, event in (await self._events.reserved(household.id, fields.meal_ids)).items()
                if event.id != except_id
            }
            if reserved:
                meal_id, event = next(iter(reserved.items()))
                raise conflict(
                    f"Ready-made meal {meal_id} is already reserved for {event.day.isoformat()}.",
                    code=ProblemCode.MEAL_RESERVED,
                )
            # A planner day (#239) can have reserved it too, unless it is the event's own day: that day lets go of its
            # meals to the event when it is proposed again.
            if planned := await self._meals.planner_reserved(household.id, fields.meal_ids, except_day=fields.day):
                raise conflict(
                    f"Ready-made meal {next(iter(planned))} is already reserved for a day the planner gave it to.",
                    code=ProblemCode.MEAL_RESERVED,
                )


def _check_dates(fields: EventFields, today: date) -> None:
    """422 for a day before today, or a leftovers source day outside the fridge window."""
    if fields.day < today:
        raise unprocessable(f"date is before today ({today.isoformat()}).")
    if fields.source_day is not None:
        if fields.source_day < today:
            raise unprocessable(f"source.date is before today ({today.isoformat()}).")
        if fields.source_day >= fields.day:
            raise unprocessable("source.date must be before date.")
        if (fields.day - fields.source_day).days > FRIDGE_DAYS:
            raise unprocessable(f"source.date must be at most {FRIDGE_DAYS} days before date.")


def _as_fields(event: StoredEvent) -> EventFields:
    return EventFields(
        day=event.day,
        kind=event.kind,
        note=event.note,
        servings=event.servings,
        max_minutes=event.max_minutes,
        tag=event.tag,
        source_day=event.source_day,
        meal_ids=event.meal_ids,
    )
