from datetime import date

import pytest

from app.services.extras import DAY, FREEZER, NO_EXTRA, Extra, settle

D1, D2 = date(2026, 12, 14), date(2026, 12, 15)


def _settle(*, friendly=False, freezable=False, own=4, fixed=0, make=False, free=(D1,), pack=None, feeds=NO_EXTRA):
    return settle(
        leftover_friendly=friendly,
        freezable=freezable,
        own=own,
        fixed=fixed,
        day_servings=own,
        make_leftovers=make,
        free=list(free),
        fit=lambda servings: pack,
        feeds=feeds,
    )


def test_a_friendly_freezable_recipe_gets_the_freezer_with_the_setting_on():
    assert _settle(friendly=True, freezable=True, make=True).extra == Extra(FREEZER, 4)


def test_a_friendly_recipe_gets_the_first_free_day_and_none_without_one_or_with_the_setting_off():
    assert _settle(friendly=True, make=True, free=(D1, D2)).extra == Extra(DAY, 4, D1)
    assert _settle(friendly=True, make=True, free=()).extra == NO_EXTRA
    assert _settle(friendly=True, make=False).extra == NO_EXTRA


def test_a_bigger_pack_sends_the_surplus_to_a_day_or_the_freezer_only_for_a_friendly_recipe():
    assert _settle(friendly=True, pack=8).extra == Extra(DAY, 4, D1)
    assert _settle(friendly=True, freezable=True, pack=8, free=()).extra == Extra(FREEZER, 4)


@pytest.mark.parametrize("pack", [8, 50])
def test_a_bigger_pack_with_nowhere_for_its_surplus_changes_nothing(pack):
    # Not leftover friendly, even when freezable; no free day and not freezable; and an event's leftovers day.
    for settled in (
        _settle(freezable=True, pack=pack),
        _settle(friendly=True, free=(), pack=pack),
        _settle(friendly=True, freezable=True, fixed=2, pack=pack),
    ):
        assert (settled.own, settled.extra) == (4, NO_EXTRA)


def test_a_surplus_that_would_make_a_freezer_box_too_big_is_not_saved_in_part():
    # A ready-made meal holds at most 50 servings: 46 more next to the 4 fit, 47 don't.
    assert _settle(friendly=True, freezable=True, make=True, pack=54).extra == Extra(FREEZER, 50)
    assert _settle(friendly=True, freezable=True, make=True, pack=55).extra == Extra(FREEZER, 4)
    assert _settle(friendly=True, freezable=True, free=(), pack=55).extra == NO_EXTRA


def test_a_smaller_pack_comes_off_the_extra_and_never_the_own_servings():
    settled = _settle(friendly=True, freezable=True, make=True, pack=6)
    assert (settled.own, settled.extra) == (4, Extra(FREEZER, 2))
    settled = _settle(friendly=True, freezable=True, make=True, pack=3)
    assert (settled.own, settled.extra) == (4, NO_EXTRA)
    assert (_settle(pack=2).own, _settle(pack=1).own) == (4, 4)
    # Nor the servings that an event's leftovers day eats.
    assert _settle(friendly=True, fixed=3, pack=2).total == 7


def test_a_day_without_cooking_eats_first_and_a_small_pack_never_takes_from_it():
    feeds = Extra(DAY, 3, D2)

    # Whatever the setting says, and before the freezer.
    assert _settle(friendly=True, make=False, feeds=feeds).extra == feeds
    assert _settle(friendly=True, freezable=True, make=True, feeds=feeds).extra == feeds
    # Not without the tag, nor when an event's leftovers day already eats from the dinner.
    assert _settle(feeds=feeds).extra == NO_EXTRA
    assert _settle(friendly=True, fixed=4, feeds=feeds).extra == NO_EXTRA
    small = _settle(friendly=True, feeds=feeds, pack=5)
    assert (small.own, small.extra) == (4, feeds)
    assert _settle(friendly=True, feeds=feeds, pack=9).extra == Extra(DAY, 5, D2)
