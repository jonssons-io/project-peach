"""What confirming a draft and clearing do to the planned days (#84, #435): which stay, which go, where the gaps are."""

from dataclasses import replace
from datetime import date, timedelta
from uuid import uuid4

from app.repositories.protocols import PlanDayFields, PlanDinnerFields, StoredPlan
from app.services.plan_merge import changes, changes_of, cleared, merge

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


def _day_offsets(days) -> list[int]:
    return [(day - DAY).days for day in days]


def test_a_draft_after_the_active_plan_leaves_a_gap_between_them():
    active, draft = _plan("active", 0, 6), _plan("draft", 9, 15)
    changed = changes_of(draft, active, None, TODAY)
    merged = merge(active, draft, changed)

    assert _offsets(merged.gaps) == [7, 8]
    assert (merged.first_day, merged.last_day) == (DAY, DAY + timedelta(days=15))
    assert changed.start == DAY + timedelta(days=9)


def test_a_draft_right_after_the_active_plan_leaves_no_gap():
    active, draft = _plan("active", 0, 6), _plan("draft", 7, 13)
    changed = changes_of(draft, active, None, TODAY)
    merged = merge(active, draft, changed)

    assert merged.gaps == ()
    assert merged.last_day == DAY + timedelta(days=13)


def test_an_overlapping_draft_replaces_the_days_it_covers_and_keeps_the_later_ones():
    active, draft = _plan("active", 0, 13), _plan("draft", 3, 8)
    changed = changes_of(draft, active, None, TODAY)
    merged = merge(active, draft, changed)

    assert merged.gaps == ()
    assert changed.start == DAY + timedelta(days=3)
    assert _day_offsets(changed.replaced) == [3, 4, 5, 6, 7, 8]
    assert _day_offsets(changed.later) == [9, 10, 11, 12, 13]
    assert changed.dropped(keep_later=draft.keep_later_dinners) == changed.replaced
    assert (merged.first_day, merged.last_day) == (DAY, DAY + timedelta(days=13))


def test_a_draft_that_doesnt_keep_later_dinners_deletes_the_active_days_after_it():
    active, draft = _plan("active", 0, 13), _plan("draft", 3, 8, keep=False)
    changed = changes_of(draft, active, None, TODAY)
    merged = merge(active, draft, changed)

    assert _day_offsets(changed.dropped(keep_later=draft.keep_later_dinners)) == list(range(3, 14))
    assert merged.last_day == DAY + timedelta(days=8)
    assert merged.gaps == ()


def test_not_keeping_later_dinners_changes_nothing_when_the_active_plan_ends_first():
    active, draft = _plan("active", 0, 6), _plan("draft", 9, 15, keep=False)
    changed = changes_of(draft, active, None, TODAY)
    merged = merge(active, draft, changed)

    assert _offsets(merged.gaps) == [7, 8]
    assert merged.last_day == DAY + timedelta(days=15)


def test_a_draft_before_the_active_plan_leaves_a_gap_before_the_kept_days():
    active, draft = _plan("active", 6, 12), _plan("draft", 0, 2)
    changed = changes_of(draft, active, None, TODAY)
    merged = merge(active, draft, changed)

    assert _offsets(merged.gaps) == [3, 4, 5]
    assert (merged.first_day, merged.last_day) == (DAY, DAY + timedelta(days=12))


def test_a_draft_before_the_active_plan_that_doesnt_keep_later_dinners_replaces_it_whole():
    active, draft = _plan("active", 6, 12), _plan("draft", 0, 2, keep=False)
    changed = changes_of(draft, active, None, TODAY)
    merged = merge(active, draft, changed)

    assert merged.gaps == ()
    assert (merged.first_day, merged.last_day) == (DAY, DAY + timedelta(days=2))


def test_a_draft_day_before_today_isnt_merged_and_the_active_days_before_it_stay():
    active, draft = _plan("active", -5, 3), _plan("draft", -2, 6)
    changed = changes_of(draft, active, None, TODAY)
    merged = merge(active, draft, changed)

    assert changed.start == DAY
    assert merged.gaps == ()
    assert (merged.first_day, merged.last_day) == (DAY - timedelta(days=5), DAY + timedelta(days=6))


def test_a_first_plan_replaces_no_planned_day():
    changed = changes(DAY, DAY + timedelta(days=6), None, None, TODAY)

    assert (changed.replaced, changed.later, changed.hand_added, changed.edited) == ((), (), (), ())
    assert changed.start == DAY


def test_the_hand_added_days_in_the_period_are_kept_or_replaced_and_the_others_are_not_answered():
    hand = _plan("hand", -1, 9)

    changed = changes(DAY + timedelta(days=2), DAY + timedelta(days=4), None, hand, TODAY)

    assert _day_offsets(changed.hand_added) == [2, 3, 4]
    assert changed.hand_dropped(keep_hand_added=True) == ()
    assert changed.hand_dropped(keep_hand_added=False) == changed.hand_added


def test_a_hand_added_day_whose_copy_the_draft_changed_is_replaced_either_way():
    draft = _plan("draft", 2, 5)
    draft = replace(
        draft, days=tuple(replace(day, copy_edited=day.day == DAY + timedelta(days=3)) for day in draft.days)
    )

    changed = changes_of(draft, None, _plan("hand", 2, 4), TODAY)

    assert _day_offsets(changed.hand_added) == [2, 4]
    assert _day_offsets(changed.edited) == [3]
    assert changed.hand_dropped(keep_hand_added=True) == changed.edited
    assert _day_offsets(changed.hand_dropped(keep_hand_added=False)) == [2, 3, 4]


def test_an_edited_copy_of_a_hand_added_day_that_is_gone_is_not_answered():
    draft = _plan("draft", 2, 2)
    draft = replace(draft, days=tuple(replace(day, copy_edited=True) for day in draft.days))

    assert changes_of(draft, None, None, TODAY).edited == ()


def test_a_draft_confirmed_later_than_it_started_changes_no_day_before_today():
    changed = changes_of(_plan("draft", -3, 2), _plan("active", -5, 4), _plan("hand", -3, 0), TODAY)

    assert _day_offsets(changed.replaced) == [0, 1, 2]
    assert _day_offsets(changed.later) == [3, 4]
    assert _day_offsets(changed.hand_added) == [0]


def test_a_day_without_a_dinner_is_a_planned_day_too():
    active = _plan("active", 0, 2)
    active = replace(active, days=tuple(replace(day, dinner=None) for day in active.days))

    assert _day_offsets(changes(DAY, DAY + timedelta(days=1), active, None, TODAY).replaced) == [0, 1]
    assert _day_offsets(cleared(active, TODAY)) == [0, 1, 2]


def test_clearing_removes_the_days_from_today_on():
    assert _day_offsets(cleared(_plan("active", -2, 3), TODAY)) == [0, 1, 2, 3]
    assert cleared(None, TODAY) == ()
