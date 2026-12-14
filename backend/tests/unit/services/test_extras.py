from datetime import date

from app.services.extras import DAY, FREEZER, NO_EXTRA, Extra, settle

D1, D2 = date(2026, 12, 14), date(2026, 12, 15)


def _settle(*, friendly=False, freezable=False, own=4, fixed=0, make=False, free=(D1,), pack=None):
    return settle(
        leftover_friendly=friendly,
        freezable=freezable,
        own=own,
        fixed=fixed,
        day_servings=own,
        make_leftovers=make,
        free=list(free),
        fit=lambda servings: pack,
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


def test_a_bigger_pack_strands_the_surplus_of_a_recipe_that_is_not_leftover_friendly_even_when_freezable():
    settled = _settle(freezable=True, pack=8)
    assert (settled.own, settled.extra, settled.stranded) == (8, NO_EXTRA, True)


def test_a_smaller_pack_comes_off_the_extra_first_then_the_own_servings():
    settled = _settle(friendly=True, freezable=True, make=True, pack=6)
    assert (settled.own, settled.extra) == (4, Extra(FREEZER, 2))
    assert _settle(pack=2).own == 2
    assert _settle(pack=0).own == 1
