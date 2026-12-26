"""What a day keeps when its events change (#373), as a pure rule: `planner.keeps`."""

import uuid
from datetime import date

import pytest

from app.repositories.protocols import DaySide, IngredientSideFields, MainSide, RecipeSideFields
from app.services.planner import Candidate, DayRules, KeptSides, SideRecipes, keeps

MON = date(2026, 12, 14)
SLAW, MASH, CARROTS, SALAD = (RecipeSideFields(uuid.uuid4()) for _ in range(4))
CUCUMBER = IngredientSideFields(uuid.uuid4())
SIDES = SideRecipes(
    minutes={SLAW.recipe_id: 15, MASH.recipe_id: 30, CARROTS.recipe_id: 25, SALAD.recipe_id: 0},
    leftover_friendly=frozenset({SLAW.recipe_id}),
)


def _main(minutes=40, *, tags=(), always=(), varied=()) -> Candidate:
    sides = (*(MainSide(s, always=True) for s in always), *(MainSide(s, always=False) for s in varied))
    return Candidate(id=uuid.uuid4(), name="Egen", cooking_minutes=minutes, special_tags=tags, sides=sides)


def _day(limit: int | None = None, **rules) -> DayRules:
    return DayRules(day=MON, max_minutes=limit, **rules)


COLD = _day(no_cooking=True)


def _keeps(recipe, before, after, *sides, **how) -> KeptSides | None:
    return keeps(recipe, sides, before, after, SIDES, **({"cooked": True} | how))


@pytest.mark.parametrize(
    ("before", "after", "kept"),
    [
        (_day(), _day(servings=6), True),
        (_day(), _day(40), True),
        (_day(), _day(39), False),
        (_day(60), _day(39), False),
        # It was over the limit already: only a shorter one replaces it.
        (_day(30), _day(20), False),
        (_day(30), _day(30, servings=6), True),
        (_day(20), _day(30), True),
        # A limit it broke doesn't excuse the stricter rule.
        (_day(30), COLD, False),
        (_day(), COLD, False),
        (COLD, _day(20), True),
    ],
)
def test_the_time_a_dinner_takes(before, after, kept):
    assert (_keeps(_main(40), before, after) is not None) == kept


@pytest.mark.parametrize(
    ("tags", "before", "after", "kept"),
    [
        (("Fest",), None, "FEST", True),
        ((), None, "Fest", False),
        (("Jul",), None, "Fest", False),
        (("Fest",), "Fest", None, False),
        ((), "Fest", None, True),
        (("Jul",), "Fest", None, False),
        (("Fest",), "Fest", "Jul", False),
        # Placed by hand: it had the wrong tag, or none on an ordinary day, already.
        (("Påsk",), "Fest", "Jul", True),
        (("Fest",), None, None, True),
    ],
)
def test_the_special_tag(tags, before, after, kept):
    found = _keeps(_main(tags=tags), _day(special_tag=before), _day(special_tag=after, servings=6))
    assert (found is not None) == kept


def test_leftovers_of_a_special_recipe_suit_an_ordinary_day_and_ready_made_meals_dont():
    crayfish = _main(tags=("Fest",))
    before, after = _day(special_tag="Fest"), _day()
    assert _keeps(crayfish, before, after, cooked=False, leftovers=True) is not None
    assert _keeps(crayfish, before, after, cooked=False) is None
    assert _keeps(_main(), after, before, cooked=False, leftovers=True) is None


def test_a_day_that_eats_leftovers_is_judged_by_the_sides_it_makes():
    recipe = _main(90, always=[SLAW, MASH])
    made, eaten = (DaySide(SLAW, leftovers=True), DaySide(MASH)), (DaySide(SLAW), DaySide(MASH, leftovers=True))

    def stays(limit, sides) -> bool:
        return _keeps(recipe, _day(), limit, *sides, cooked=False, leftovers=True) is not None

    assert stays(_day(30), made)
    assert not stays(_day(29), made)
    assert stays(_day(15), eaten)
    assert not stays(COLD, eaten)
    assert stays(COLD, [DaySide(SLAW, leftovers=True), DaySide(MASH, leftovers=True)])
    # A side that was taken off the recipe is gone from the day too.
    assert stays(COLD, [DaySide(CARROTS)])


def test_only_a_varied_side_that_stops_fitting_is_replaced():
    toast = _main(0, always=[CUCUMBER], varied=[CARROTS, SALAD])
    had = (DaySide(CUCUMBER), DaySide(CARROTS))

    assert _keeps(toast, _day(), COLD, *had) == KeptSides((DaySide(CUCUMBER),), (SALAD,))
    for cooked in (True, False):
        assert _keeps(toast, _day(), _day(20), *had, cooked=cooked) == KeptSides((DaySide(CUCUMBER),), (SALAD,))
        assert _keeps(toast, _day(20), _day(10), *had, cooked=cooked) == KeptSides((DaySide(CUCUMBER),), (SALAD,))
        # Not when the day already broke the rule and the limit isn't shorter.
        assert _keeps(toast, _day(10), _day(20), *had, cooked=cooked) == KeptSides(had)
        assert _keeps(toast, _day(20), _day(20, servings=6), *had, cooked=cooked) == KeptSides(had)
    assert _keeps(toast, COLD, COLD, *had) == KeptSides(had)
    assert _keeps(toast, COLD, _day(20), *had, cooked=False) == KeptSides(had)
    # And there is nothing to replace it with, or an always served side is too slow as well.
    assert _keeps(_main(0, varied=[CARROTS]), _day(), COLD, DaySide(CARROTS)) is None
    slow = _main(0, always=[MASH], varied=[CARROTS, SALAD])
    assert _keeps(slow, _day(), COLD, DaySide(MASH), DaySide(CARROTS)) is None
    assert _keeps(slow, _day(), _day(29), DaySide(MASH), DaySide(CARROTS)) is None
    assert _keeps(slow, _day(), _day(30), DaySide(MASH), DaySide(CARROTS)) is not None
