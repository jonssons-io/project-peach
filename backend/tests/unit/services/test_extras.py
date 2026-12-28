from datetime import date
from uuid import UUID

import pytest

from app.generated.models import FreezerMode
from app.services.extras import DAY, FREEZER, NO_EXTRA, Extra, settle
from app.services.packs import Need, PackOffer

D1, D2 = date(2026, 12, 14), date(2026, 12, 15)


def _settle(
    *,
    friendly=False,
    freezable=False,
    own=4,
    standard=4,
    fixed=0,
    make=False,
    free=(D1,),
    pack=None,
    feeds=NO_EXTRA,
    tolerance=20,
):
    """`pack` is how many servings the main protein's pack is enough for, at 100 g each."""

    def fit(servings: int) -> PackOffer | None:
        need = Need(UUID(int=1), 100 * servings, FreezerMode.WHOLE_PACK, servings=servings, tolerance=tolerance)
        return None if pack is None or need.within_tolerance(100 * pack) else PackOffer(need, 100 * pack)

    return settle(
        leftover_friendly=friendly,
        freezable=freezable,
        own=own,
        fixed=fixed,
        day_servings=standard,
        make_leftovers=make,
        free=list(free),
        fit=fit,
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


NOWHERE, ON_A_DAY = NO_EXTRA, Extra(DAY, 3, D1)


@pytest.mark.parametrize(
    ("make", "free", "pack", "freezable", "extra"),
    [
        # The table of #442, for a household of 3. The rows that will give both a leftovers day and a box keep the
        # leftovers day they have, and the pack stays.
        (True, True, 4, False, ON_A_DAY),
        (True, True, 7, False, ON_A_DAY),
        (True, True, 9, False, ON_A_DAY),
        (True, True, 150, False, ON_A_DAY),
        (False, True, 6, True, ON_A_DAY),
        (False, True, 6, False, ON_A_DAY),
        (False, False, 6, True, Extra(FREEZER, 3)),
        (False, False, 6, False, NOWHERE),
        (False, True, 5, True, Extra(FREEZER, 2)),
        (False, True, 5, False, NOWHERE),
        (False, True, 9, True, NOWHERE),
        (False, False, 9, True, NOWHERE),
        # The second of these changes with point 4: seven is within the tolerance of six, so it then gives a box of 3.
        (False, True, 7, True, ON_A_DAY),
        (False, False, 7, True, NOWHERE),
        (False, True, 150, True, NOWHERE),
        # A box that is proposed is one extra dinner already.
        (True, True, 7, True, Extra(FREEZER, 3)),
        (True, True, 8, True, Extra(FREEZER, 3)),
        (True, True, 150, True, Extra(FREEZER, 3)),
        (True, True, 4, True, Extra(FREEZER, 1)),
    ],
)
def test_what_a_pack_does_with_the_extra(make, free, pack, freezable, extra):
    settled = _settle(
        friendly=True, freezable=freezable, own=3, standard=3, make=make, free=(D1, D2) if free else (), pack=pack
    )

    assert (settled.own, settled.extra) == (3, extra)


def test_a_pack_makes_a_leftovers_day_only_when_it_is_not_too_big_for_both():
    assert _settle(friendly=True, freezable=True, pack=9, tolerance=20).extra == Extra(DAY, 4, D1)
    assert _settle(friendly=True, freezable=True, pack=9, tolerance=0).extra == NO_EXTRA


def test_a_pack_never_makes_a_box_bigger_than_one_extra_dinner():
    # A day with more servings gets a box for as many again. No pack makes it bigger, and a small one still shrinks it.
    more = {"friendly": True, "freezable": True, "own": 6, "standard": 3, "make": True}
    assert _settle(**more).extra == Extra(FREEZER, 6)
    assert _settle(**more, pack=15).extra == Extra(FREEZER, 6)
    assert _settle(**more, pack=8).extra == Extra(FREEZER, 2)
    # One with fewer servings has room for the surplus, whole or not at all.
    fewer = {"friendly": True, "freezable": True, "own": 1, "standard": 3, "make": True}
    assert _settle(**fewer).extra == Extra(FREEZER, 1)
    assert _settle(**fewer, pack=4).extra == Extra(FREEZER, 3)
    assert _settle(**fewer, pack=5).extra == Extra(FREEZER, 1)


def test_a_smaller_pack_comes_off_a_box_and_never_the_own_servings():
    settled = _settle(friendly=True, freezable=True, make=True, pack=6)
    assert (settled.own, settled.extra) == (4, Extra(FREEZER, 2))
    settled = _settle(friendly=True, freezable=True, make=True, pack=3)
    assert (settled.own, settled.extra) == (4, NO_EXTRA)
    assert (_settle(pack=2).own, _settle(pack=1).own) == (4, 4)
    # Nor the servings that an event's leftovers day eats.
    assert _settle(friendly=True, fixed=3, pack=2).total == 7


@pytest.mark.parametrize("pack", [None, 1, 5, 9, 150])
def test_a_day_without_cooking_eats_first_and_gets_its_own_servings_whatever_the_pack(pack):
    feeds = Extra(DAY, 3, D2)

    # Whatever the setting says, and before the freezer.
    assert _settle(friendly=True, make=False, feeds=feeds, pack=pack).extra == feeds
    assert _settle(friendly=True, freezable=True, make=True, feeds=feeds, pack=pack).extra == feeds
    # Not without the tag, nor when an event's leftovers day already eats from the dinner.
    assert _settle(feeds=feeds, pack=pack).extra == NO_EXTRA
    assert _settle(friendly=True, fixed=4, feeds=feeds, pack=pack).extra == NO_EXTRA
