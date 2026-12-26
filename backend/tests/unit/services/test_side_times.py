"""A side's cooking time on cooking days (#361), in the planner on its own: the main and its sides are cooked at the
same time, so the longest of them is what the day's limit is about."""

import uuid
from dataclasses import replace
from datetime import date
from random import Random

import pytest

from app.repositories.protocols import (
    IngredientSideFields,
    LimitedTimeReason,
    MainSide,
    PlanDayFields,
    PlanDinnerFields,
    ReadyMeal,
    RecipeSideFields,
    WeekdayTimeReason,
)
from app.services.planner import (
    Candidate,
    DayRules,
    History,
    Rules,
    SideRecipes,
    SideTimeReason,
    broken_rules,
    nearby_of,
    pick_sides,
    propose,
)
from app.services.ready_meals import ReadyStock
from app.weekdays import WEEKDAYS

MON = date(2026, 12, 14)
SALAD, RICE, MASH, GRATIN, BAKED = (RecipeSideFields(uuid.uuid4()) for _ in range(5))
BREAD = IngredientSideFields(uuid.uuid4())
SIDES = SideRecipes(
    minutes={
        SALAD.recipe_id: 10,
        RICE.recipe_id: 20,
        MASH.recipe_id: 45,
        GRATIN.recipe_id: 60,
        BAKED.recipe_id: 60,
    }
)
RULES = Rules(
    max_cooking_minutes=dict.fromkeys(WEEKDAYS),
    protein_gap_days=0,
    protein_family_gap_days=0,
    recipe_gap_days=0,
    favourite_recipe_gap_days=0,
)


def _main(name="Gryta", *, minutes=30, always=(), varied=()) -> Candidate:
    sides = (*(MainSide(side, always=True) for side in always), *(MainSide(side, always=False) for side in varied))
    return Candidate(id=uuid.uuid4(), name=name, cooking_minutes=minutes, sides=sides)


def _broken(recipe: Candidate, limit: int | None, made=None, **day):
    return broken_rules(recipe, DayRules(MON, limit, **day), RULES, nearby_of(MON, []), SIDES, made)


def _propose(limit: int | None, *mains: Candidate, seed=1, **more) -> PlanDayFields:
    [day] = propose(
        [DayRules(MON, limit)],
        mains,
        rules=RULES,
        history=History(),
        servings=4,
        random=Random(seed),
        side_recipes=SIDES,
        **more,
    )
    return day


def _names(side: RecipeSideFields, limit: int):
    return (SideTimeReason(WeekdayTimeReason(limit), side.recipe_id, SIDES.minutes[side.recipe_id]),)


def test_the_tickets_example_fits_45_minutes_but_not_40():
    recipe = _main(minutes=30, always=[MASH])

    assert _broken(recipe, 45) == ()
    assert _broken(recipe, 40) == _names(MASH, 40)
    assert _broken(recipe, None) == ()


def test_the_times_are_never_added_together():
    assert _broken(_main(minutes=30, always=[RICE, SALAD, BREAD], varied=[RICE]), 30) == ()


@pytest.mark.parametrize("minutes", [60, 90])
def test_the_rule_is_about_the_main_when_no_side_takes_longer(minutes):
    assert _broken(_main(minutes=minutes, always=[GRATIN]), 30) == (WeekdayTimeReason(30),)


def test_the_rule_is_there_once_with_the_first_of_the_slowest_sides():
    recipe = _main(minutes=50, always=[MASH, GRATIN, BAKED])

    assert _broken(recipe, 30) == _names(GRATIN, 30)
    assert _broken(recipe, 30, limited_time=True) == (SideTimeReason(LimitedTimeReason(30), GRATIN.recipe_id, 60),)


def test_a_varied_side_counts_only_when_none_fits_and_then_the_quickest():
    assert _broken(_main(varied=[GRATIN, RICE]), 30) == ()
    assert _broken(_main(varied=[GRATIN, BREAD]), 30) == ()
    assert _broken(_main(varied=[GRATIN, MASH]), 30) == _names(MASH, 30)
    # An always served side that takes longer is still the one named.
    assert _broken(_main(always=[BAKED], varied=[GRATIN, MASH]), 30) == _names(BAKED, 30)
    assert _broken(_main(always=[MASH], varied=[GRATIN, RICE]), 30) == _names(MASH, 30)


def test_the_sides_a_day_has_count_rather_than_those_the_recipe_would_bring():
    recipe = _main(always=[MASH], varied=[GRATIN, RICE])

    assert _broken(recipe, 30, made=[RICE]) == ()
    assert _broken(recipe, 30, made=[MASH, GRATIN]) == _names(GRATIN, 30)
    assert _broken(replace(recipe, cooking_minutes=40), 30, made=[]) == (WeekdayTimeReason(30),)


def test_the_planner_never_picks_a_recipe_with_a_side_that_takes_too_long():
    slow = [_main("Alltid", always=[MASH]), _main("Tillval", varied=[MASH, GRATIN])]
    fits = _main("Passar", always=[RICE], varied=[GRATIN, SALAD])

    for seed in range(20):
        assert _propose(30, *slow, fits, seed=seed).dinner.recipe_id == fits.id


def test_a_day_that_only_sides_leave_empty_says_the_time_rule_without_a_side():
    day = _propose(30, _main(always=[MASH]))

    assert (day.dinner, day.no_suitable_option) == (None, (WeekdayTimeReason(30),))


def test_a_recipe_ruled_out_by_a_side_can_still_be_eaten_ready_made():
    recipe = _main(always=[MASH])
    box = ReadyMeal(id=uuid.uuid4(), recipe_id=recipe.id, recipe_name="Gryta", servings=4, added_on=date(2026, 12, 1))

    day = _propose(30, recipe, ready=ReadyStock([box]))

    assert (day.dinner, [meal.id for meal in day.meals]) == (None, [box.id])


def _picked(recipe: Candidate, limit: int | None, seed: int, needed: dict | None = None):
    dinner = PlanDinnerFields(recipe_id=recipe.id, recipe_name=recipe.name, servings=4)
    [day] = pick_sides(
        [PlanDayFields(day=MON, dinner=dinner)],
        [recipe],
        side_recipes=needed or {},
        random=Random(seed),
        limits={MON: limit},
        side_times=SIDES,
    )
    return day.dinner.sides


def test_a_varied_side_is_picked_among_those_that_fit_or_is_the_quickest_when_none_does():
    recipe = _main(always=[MASH], varied=[GRATIN, RICE, SALAD])
    slow = _main(varied=[GRATIN, MASH])

    assert {_picked(recipe, 30, seed) for seed in range(20)} == {(MASH, RICE), (MASH, SALAD)}
    assert {_picked(recipe, None, seed) for seed in range(20)} == {(MASH, GRATIN), (MASH, RICE), (MASH, SALAD)}
    assert {_picked(slow, 30, seed) for seed in range(20)} == {(MASH,)}
    # The side the picker named, or another that is as quick.
    assert {_picked(_main(varied=[GRATIN, BAKED]), 30, seed) for seed in range(20)} == {(GRATIN,), (BAKED,)}


def test_a_side_that_fits_goes_before_one_that_reuses_an_ingredient():
    cream = uuid.uuid4()
    recipe = replace(_main(varied=[GRATIN, RICE]), ingredient_ids=frozenset({cream}))
    lines = {GRATIN.recipe_id: frozenset({cream})}

    assert {_picked(recipe, 30, seed, lines) for seed in range(20)} == {(RICE,)}
    assert {_picked(recipe, 60, seed, lines) for seed in range(20)} == {(GRATIN,)}
