"""Merging a draft into the active plan when it is confirmed (#84)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from app.repositories.protocols import PlanDayFields, StoredPlan


@dataclass(frozen=True)
class Merge:
    """What confirming a draft does to the active plan. The active plan's days from `start` to `drop_through` (to its
    end when None) are deleted, the draft's days from `start` on move into it, `gaps` are the days between that no
    dinner fills, and the merged plan spans `first_day` to `last_day`."""

    start: date
    drop_through: date | None
    gaps: tuple[PlanDayFields, ...]
    first_day: date
    last_day: date


def merge(active: StoredPlan, draft: StoredPlan, today: date) -> Merge:
    """The merge of the draft into the active plan. The active plan's days before the draft are kept, the draft's days
    replace the active plan's in the draft's period, the active plan's days after it are kept when the draft's
    `keep_later_dinners` says so and deleted otherwise, and days no plan has between them become empty days. A draft
    day before today isn't merged: days before today never change."""
    start = max(draft.first_day, today)
    keep = draft.keep_later_dinners
    present = (
        {day.day for day in active.days if day.day < start}
        | {day.day for day in draft.days if day.day >= start}
        | {day.day for day in active.days if keep and day.day > draft.last_day}
    )
    first_day, last_day = min(present), max(present)
    gaps = tuple(
        PlanDayFields(day=day, dinner=None)
        for day in (first_day + timedelta(days=n) for n in range((last_day - first_day).days + 1))
        if day not in present
    )
    return Merge(
        start=start,
        drop_through=draft.last_day if keep else None,
        gaps=gaps,
        first_day=first_day,
        last_day=last_day,
    )
