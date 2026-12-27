"""When a frozen ingredient is taken out for a dinner: the thaw reminders are sent then, and from then on a day keeps a
pack that is too big for it (#411). Plain code, no I/O."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

STOCKHOLM = ZoneInfo("Europe/Stockholm")
# 18:00 the evening before (or `thawDaysAhead` days before), 09:00 on the morning of the cooking day for "Samma dag".
EVENING = time(18, 0)
MORNING = time(9, 0)


def moment_of(day: date, thaw_days_ahead: int) -> datetime:
    """When to take out an ingredient for a dinner on `day`, as a UTC instant."""
    if thaw_days_ahead == 0:
        local = datetime.combine(day, MORNING, tzinfo=STOCKHOLM)
    else:
        local = datetime.combine(day - timedelta(days=thaw_days_ahead), EVENING, tzinfo=STOCKHOLM)
    return local.astimezone(ZoneInfo("UTC"))


def thawing(day: date, thaw_days_ahead: int | None, now: datetime) -> bool:
    """Whether the ingredient may be out of the freezer already for a dinner on `day`: its moment has come, or, without
    one, the day itself has."""
    if thaw_days_ahead is None:
        return now.astimezone(STOCKHOLM).date() >= day
    return now >= moment_of(day, thaw_days_ahead)
