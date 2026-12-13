"""The merge of a draft into the active plan (#84): which days stay, which go and where the gaps are."""

from datetime import date, timedelta
from uuid import uuid4

from app.repositories.protocols import PlanDayFields, PlanDinnerFields, StoredPlan
from app.services.plan_merge import merge

DAY = date(2026, 12, 14)
TODAY = DAY


def _plan(status: str, first: int, last: int, *, keep: bool = True) -> StoredPlan:
    days = tuple(
        PlanDayFields(
            day=DAY + timedelta(days=n), dinner=PlanDinnerFields(recipe_id=uuid4(), recipe_name=f"R{n}", servings=4)
        )
        for n in range(first, last + 1)
    )
    return StoredPlan(
        id=uuid4(),
        status=status,
        first_day=DAY + timedelta(days=first),
        last_day=DAY + timedelta(days=last),
        days=days,
        keep_later_dinners=keep,
    )


def _offsets(days) -> list[int]:
    return [(day.day - DAY).days for day in days]


def test_a_draft_after_the_active_plan_leaves_a_gap_between_them():
    merged = merge(_plan("active", 0, 6), _plan("draft", 9, 15), TODAY)

    assert _offsets(merged.gaps) == [7, 8]
    assert (merged.first_day, merged.last_day) == (DAY, DAY + timedelta(days=15))
    assert merged.start == DAY + timedelta(days=9)


def test_a_draft_right_after_the_active_plan_leaves_no_gap():
    merged = merge(_plan("active", 0, 6), _plan("draft", 7, 13), TODAY)

    assert merged.gaps == ()
    assert merged.last_day == DAY + timedelta(days=13)


def test_an_overlapping_draft_replaces_the_days_it_covers_and_keeps_the_later_ones():
    merged = merge(_plan("active", 0, 13), _plan("draft", 3, 8), TODAY)

    assert merged.gaps == ()
    assert merged.start == DAY + timedelta(days=3)
    assert merged.drop_through == DAY + timedelta(days=8)
    assert (merged.first_day, merged.last_day) == (DAY, DAY + timedelta(days=13))


def test_a_draft_that_doesnt_keep_later_dinners_deletes_the_active_days_after_it():
    merged = merge(_plan("active", 0, 13), _plan("draft", 3, 8, keep=False), TODAY)

    assert merged.drop_through is None
    assert merged.last_day == DAY + timedelta(days=8)
    assert merged.gaps == ()


def test_not_keeping_later_dinners_changes_nothing_when_the_active_plan_ends_first():
    merged = merge(_plan("active", 0, 6), _plan("draft", 9, 15, keep=False), TODAY)

    assert _offsets(merged.gaps) == [7, 8]
    assert merged.last_day == DAY + timedelta(days=15)


def test_a_draft_before_the_active_plan_leaves_a_gap_before_the_kept_days():
    merged = merge(_plan("active", 6, 12), _plan("draft", 0, 2), TODAY)

    assert _offsets(merged.gaps) == [3, 4, 5]
    assert (merged.first_day, merged.last_day) == (DAY, DAY + timedelta(days=12))


def test_a_draft_before_the_active_plan_that_doesnt_keep_later_dinners_replaces_it_whole():
    merged = merge(_plan("active", 6, 12), _plan("draft", 0, 2, keep=False), TODAY)

    assert merged.gaps == ()
    assert (merged.first_day, merged.last_day) == (DAY, DAY + timedelta(days=2))


def test_a_draft_day_before_today_isnt_merged_and_the_active_days_before_it_stay():
    merged = merge(_plan("active", -5, 3), _plan("draft", -2, 6), DAY)

    assert merged.start == DAY
    assert merged.gaps == ()
    assert (merged.first_day, merged.last_day) == (DAY - timedelta(days=5), DAY + timedelta(days=6))
