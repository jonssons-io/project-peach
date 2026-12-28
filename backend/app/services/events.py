"""Event service — events on the household's days, and the rules for which events a day can have.

Every change locks the household's plans first (`PlanRepository.lock_plans`), as plan changes do. That serialises event
changes per household, so the rules that span several events (which kinds share a day, a leftovers source day must
cook, a meal is reserved once) hold, and the plan days that follow the change (`PlanService.follow_events`: a dinner
stays unless the event makes another one necessary, #373) are written in the same transaction.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace
from datetime import date, timedelta
from uuid import UUID

from app.generated.models import (
    LeftoversFromDay,
    PlanEvent,
    PlanEventInput,
    SlotReadyMeals,
    UnusedBought,
)
from app.repositories.protocols import (
    EventFields,
    EventRepositoryProtocol,
    FreezerMealRepositoryProtocol,
    PlanRepositoryProtocol,
    RecipeRepositoryProtocol,
    StoredEvent,
    StoredFreezerMeal,
)
from app.services.by_hand import Refusal
from app.services.calendar_trigger import CalendarSyncTriggerProtocol, NoCalendarSync
from app.services.errors import conflict, not_found, unprocessable
from app.services.event_checks import DayRefusal, boxes_refusal, dates_refusal, day_refusal, reserved_refusal
from app.services.extras import FRIDGE_DAYS
from app.services.household import Household
from app.services.plans import PlanService
from app.services.ready_meals import to_take

NOT_FOUND = "Event not found."
MAX_LIST_DAYS = 366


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
        _accept(dates_refusal(fields, today))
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
        _accept(dates_refusal(fields, today))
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
            found = await self._meals.lock_for_reserving(household.id, fields.meal_ids)
            planned = await self._meals.planned_from_of(household.id, fields.meal_ids)
            _accept(boxes_refusal(fields.day, fields.meal_ids, found, planned))

    async def _check_day(self, household: Household, fields: EventFields, *, except_id: UUID | None) -> None:
        """409 when the day can't take the event, looking at every other event (`except_id` is the one changed)."""
        _accept(day_refusal(fields, await self._nearby(household.id, fields.day, except_id)))
        if fields.meal_ids:
            by_event, by_planner = await self._reservations(household.id, fields.day, fields.meal_ids, except_id)
            _accept(reserved_refusal(fields.meal_ids, by_event, by_planner))

    async def _nearby(self, household_id: str, day: date, except_id: UUID | None = None) -> Sequence[StoredEvent]:
        """The events that `day_refusal` looks at, without `except_id`."""
        reach = timedelta(days=FRIDGE_DAYS)
        events = await self._events.list_between(household_id, day - reach, day + reach)
        return [event for event in events if event.id != except_id]

    async def _reservations(
        self, household_id: str, day: date, meal_ids: Sequence[UUID], except_id: UUID | None = None
    ) -> tuple[dict[UUID, StoredEvent], set[UUID]]:
        """Which of the meals another day has reserved, as `reserved_refusal` takes them: by an event and by the
        planner."""
        by_event = await self._events.reserved(household_id, meal_ids)
        by_planner = await self._meals.planner_reserved(household_id, meal_ids, except_day=day)
        return {meal_id: event for meal_id, event in by_event.items() if event.id != except_id}, by_planner

    async def ready_meals(self, household: Household, plan_id: UUID, day: date) -> SlotReadyMeals:
        """The ready-made meals a day of a plan can eat (#434). 404 when the plan doesn't have the day."""
        await self._plan_service.check_plan_day(household, plan_id, day)
        return await self._ready_meals(household.id, day)

    async def _ready_meals(self, household_id: str, day: date) -> SlotReadyMeals:
        """What `create` accepts as a needLeftovers event from the freezer on `day`, by recipe, or why it accepts none.
        It asks the same checks about each box, and works for any day, in a plan or not. It only reads, and locks
        nothing."""
        event = EventFields(day=day, kind="needLeftovers", note=None)
        today = await self._plans.today()
        nearby = await self._nearby(household_id, day)
        if (refusal := dates_refusal(event, today) or day_refusal(event, nearby)) is not None:
            return SlotReadyMeals.model_validate({"meals": [], "refusal": _refusal_json(refusal)})
        boxes = await self._meals.list_for_household(household_id, with_deducted=True)
        ids = {box.id for box in boxes}
        planned = {box.id: box.planned_from for box in boxes if box.planned_from is not None}
        by_event, by_planner = await self._reservations(household_id, day, list(ids))
        by_recipe: dict[UUID, list[StoredFreezerMeal]] = {}
        for box in boxes:
            if (boxes_refusal(day, [box.id], ids, planned) or reserved_refusal([box.id], by_event, by_planner)) is None:
                by_recipe.setdefault(box.recipe_id, []).append(box)
        servings = await self._plan_service.own_servings(household_id, day, nearby)
        meals = []
        for recipe_id, free in by_recipe.items():
            taken = to_take(free, servings, today)
            meals.append(
                {
                    "recipeId": recipe_id,
                    "mealIds": [box.id for box in taken],
                    "servings": sum(box.servings for box in taken),
                    "availableServings": sum(box.servings for box in free),
                }
            )
        return SlotReadyMeals.model_validate({"meals": meals, "refusal": None})


def _accept(refusal: Refusal | None) -> None:
    """Raise what a check refuses: 409 when it has a code, as every rule about other events and days does, and otherwise
    422."""
    if refusal is None:
        return
    raise unprocessable(refusal.detail) if refusal.code is None else conflict(refusal.detail, code=refusal.code)


def _refusal_json(refusal: Refusal) -> dict:
    event = refusal.event if isinstance(refusal, DayRefusal) else None
    return {
        "code": refusal.code,
        "detail": refusal.detail,
        "event": None if event is None else {"date": event.day, "kind": event.kind},
    }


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
