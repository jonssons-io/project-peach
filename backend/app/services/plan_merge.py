"""Which planned days change when a draft is confirmed (#84, #135) or the plans are cleared (#138). Plain code, no I/O.

The plan service confirms and clears exactly the days these functions answer, and the reads before it (#435) answer
the same ones, so what the household is told and what happens can't differ. Never write a rule here a second time."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, timedelta

from app.repositories.protocols import PlanDayFields, StoredPlan


@dataclass(frozen=True)
class Changes:
    """What a plan for a period does to the days planned now, once it is confirmed. `start` is the first day it brings:
    days before today never change. `replaced` and `later` are the active plan's days from `start` on, in the period and
    after it. The hand-added days in the period are in `hand_added`, which the household's choice keeps or replaces, or
    in `edited`, which the plan's own day replaces either way."""

    start: date
    replaced: tuple[date, ...] = ()
    later: tuple[date, ...] = ()
    hand_added: tuple[date, ...] = ()
    edited: tuple[date, ...] = ()

    def dropped(self, *, keep_later: bool) -> tuple[date, ...]:
        """The active plan's days that are deleted."""
        return self.replaced if keep_later else (*self.replaced, *self.later)

    def hand_dropped(self, *, keep_hand_added: bool) -> tuple[date, ...]:
        """The hand-added days that are deleted. The others in the period become days of the plan."""
        return self.edited if keep_hand_added else tuple(sorted((*self.hand_added, *self.edited)))


def changes(
    first_day: date,
    last_day: date,
    active: StoredPlan | None,
    hand: StoredPlan | None,
    today: date,
    edited: Collection[date] = (),
) -> Changes:
    """What a plan from `first_day` to `last_day` changes. `active` is the active plan whose last day hasn't passed, and
    `edited` the draft's days that were copied from a hand-added day and changed since (`PlanDayFields.copy_edited`)."""
    start = max(first_day, today)
    in_active = [day.day for day in ([] if active is None else active.days) if day.day >= start]
    in_hand = [day.day for day in ([] if hand is None else hand.days) if start <= day.day <= last_day]
    return Changes(
        start=start,
        replaced=tuple(day for day in in_active if day <= last_day),
        later=tuple(day for day in in_active if day > last_day),
        hand_added=tuple(day for day in in_hand if day not in edited),
        edited=tuple(day for day in in_hand if day in edited),
    )


def changes_of(draft: StoredPlan, active: StoredPlan | None, hand: StoredPlan | None, today: date) -> Changes:
    """What confirming the draft changes."""
    edited = {day.day for day in draft.days if day.copy_edited}
    return changes(draft.first_day, draft.last_day, active, hand, today, edited)


def cleared(active: StoredPlan | None, today: date) -> tuple[date, ...]:
    """The active plan's days that clearing removes: those from today on."""
    return () if active is None else tuple(day.day for day in active.days if day.day >= today)


@dataclass(frozen=True)
class Merge:
    """The active plan once a draft is merged into it: its `first_day` and `last_day`, and the `gaps`, the days between
    that no dinner fills."""

    gaps: tuple[PlanDayFields, ...]
    first_day: date
    last_day: date


def merge(active: StoredPlan, draft: StoredPlan, changed: Changes) -> Merge:
    """The merge of the draft into the active plan, which loses the days `changed` says. The draft's days from its
    `start` on move into it, and days no plan has between them become empty days."""
    dropped = set(changed.dropped(keep_later=draft.keep_later_dinners))
    present = {day.day for day in active.days if day.day not in dropped} | {
        day.day for day in draft.days if day.day >= changed.start
    }
    first_day, last_day = min(present), max(present)
    gaps = tuple(
        PlanDayFields(day=day, dinner=None)
        for day in (first_day + timedelta(days=n) for n in range((last_day - first_day).days + 1))
        if day not in present
    )
    return Merge(gaps=gaps, first_day=first_day, last_day=last_day)
