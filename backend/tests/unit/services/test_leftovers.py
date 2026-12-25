"""The sides of days that eat leftovers or ready-made meals (#340): which they have, who makes them and for how many."""

import uuid
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from random import Random
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.repositories.protocols import (
    DaySide,
    EventMeal,
    IngredientSideFields,
    LimitedTimeReason,
    MainSide,
    PlanDayFields,
    PlanDinnerFields,
    ReadyMeal,
    RecipeSideFields,
    StoredEvent,
    StoredPlan,
    WeekdayTimeReason,
)
from app.services.leftovers import eating_days, side_servings_made
from app.services.planner import (
    Candidate,
    DayRules,
    History,
    Rules,
    SideRecipes,
    SideTimeReason,
    broken_by_sides,
    eating_sides,
    outdated,
    pick_sides,
    propose,
)
from app.services.plans import CookingDinner, NotCookingDays, PlanService, _signature, to_model
from app.services.ready_meals import ReadyStock
from app.services.shopping_build import dinner_lines
from app.services.sides import MadeSide, unmeasured
from app.weekdays import WEEKDAYS

MONDAY = date(2026, 12, 14)
TUESDAY, WEDNESDAY = MONDAY + timedelta(days=1), MONDAY + timedelta(days=2)
JERK, STEW, SLAW, MASH, GRATIN, CABBAGE, POTATO, RICE, BEANS, SALT = (uuid.UUID(int=n) for n in range(1, 11))
SLAW_SIDE, MASH_SIDE, GRATIN_SIDE = (RecipeSideFields(recipe_id=i) for i in (SLAW, MASH, GRATIN))
RICE_SIDE, BEANS_SIDE = (IngredientSideFields(ingredient_id=i) for i in (RICE, BEANS))
INGREDIENTS = {SLAW: frozenset({CABBAGE}), MASH: frozenset({POTATO}), GRATIN: frozenset({POTATO})}
# Coleslaw is leftover friendly; mash takes 30 minutes and gratin 60.
SIDE_RECIPES = SideRecipes(minutes={SLAW: 15, MASH: 30, GRATIN: 60}, leftover_friendly=frozenset({SLAW}))


def _main(*sides: MainSide, **fields) -> Candidate:
    return Candidate(id=JERK, name="Jerk Pork", cooking_minutes=30, sides=sides, **fields)


def _always(side) -> MainSide:
    return MainSide(side, always=True, amount=Decimal(100) if isinstance(side, IngredientSideFields) else None)


def _varied(side) -> MainSide:
    return replace(_always(side), always=False)


def _cooking(day: date, *sides, servings=3, **fields) -> PlanDayFields:
    dinner = PlanDinnerFields(recipe_id=JERK, recipe_name="Jerk Pork", servings=servings, sides=sides, **fields)
    return PlanDayFields(day=day, dinner=dinner)


def _leftovers(day: date, *sides: DaySide, of=MONDAY, servings=3, picked=JERK) -> PlanDayFields:
    return PlanDayFields(
        day=day, dinner=None, leftovers_servings=servings, leftovers_of=of, sides=sides, sides_recipe_id=picked
    )


def _event(day: date, **fields) -> StoredEvent:
    return StoredEvent(id=uuid.uuid4(), day=day, kind=fields.pop("kind", "needLeftovers"), note=None, **fields)


def _box(recipe_id=JERK, name="Jerk Pork", servings=2) -> EventMeal:
    return EventMeal(id=uuid.uuid4(), recipe_id=recipe_id, recipe_name=name, servings=servings)


def _start(recipe: Candidate, days, day=TUESDAY, *, limit=None, seed=1, candidates=()):
    return eating_sides(
        eating_days(days, [])[day],
        recipe,
        days=days,
        candidates={candidate.id: candidate for candidate in (recipe, *candidates)},
        side_ingredient_ids=INGREDIENTS,
        side_recipes=SIDE_RECIPES,
        max_minutes=limit,
        random=Random(seed),
    )


# ───────── What a day eats ─────────


def test_a_day_eats_by_its_event_or_as_the_planner_made_it():
    days = [
        _cooking(MONDAY, SLAW_SIDE),
        _leftovers(TUESDAY),
        replace(_leftovers(WEDNESDAY), leftovers_of=None),
        PlanDayFields(day=date(2026, 12, 17), dinner=None, meals=(_box(), _box(STEW, "Gryta", 4))),
        PlanDayFields(day=date(2026, 12, 18), dinner=None),
    ]
    events = [
        _event(WEDNESDAY, source_day=MONDAY),
        _event(date(2026, 12, 18), meals=(_box(STEW, "Gryta", 1),)),
    ]

    eating = eating_days(days, events)

    assert {day: (meal.recipe_id, meal.servings, meal.cooked) for day, meal in eating.items()} == {
        TUESDAY: (JERK, 3, (SLAW_SIDE,)),
        WEDNESDAY: (JERK, 3, (SLAW_SIDE,)),
        date(2026, 12, 17): (JERK, 6, ()),
        date(2026, 12, 18): (STEW, 1, ()),
    }


def test_a_day_with_nothing_to_eat_eats_nothing():
    emptied = [PlanDayFields(day=MONDAY, dinner=None), _leftovers(TUESDAY)]
    no_dinner = [_cooking(MONDAY), _leftovers(TUESDAY)]

    assert eating_days(emptied, []) == {}
    assert eating_days(no_dinner, [_event(TUESDAY, kind="noDinner")]) == {}
    assert eating_days([PlanDayFields(day=MONDAY, dinner=None)], [_event(MONDAY)]) == {}


def test_a_drafts_leftovers_day_eats_from_a_day_of_the_active_plan_but_its_own_plan_goes_first():
    event = [_event(TUESDAY, source_day=MONDAY)]
    other = [_cooking(MONDAY, SLAW_SIDE)]

    assert eating_days([_leftovers(TUESDAY)], event, other)[TUESDAY].cooking_day is other[0]
    assert eating_days([PlanDayFields(day=MONDAY, dinner=None), _leftovers(TUESDAY)], event, other) == {}


def test_a_side_eaten_as_leftovers_is_there_only_while_the_cooking_day_has_it():
    eats = _leftovers(TUESDAY, DaySide(SLAW_SIDE, True), DaySide(MASH_SIDE))

    with_slaw = eating_days([_cooking(MONDAY, SLAW_SIDE), eats], [])[TUESDAY]
    without = eating_days([_cooking(MONDAY), eats], [])[TUESDAY]

    assert with_slaw.sides == (DaySide(SLAW_SIDE, True), DaySide(MASH_SIDE))
    assert without.sides == (DaySide(MASH_SIDE),)
    assert with_slaw.made == without.made == (MASH_SIDE,)


def test_sides_picked_for_another_recipe_dont_count():
    days = [_cooking(MONDAY, SLAW_SIDE), _leftovers(TUESDAY, DaySide(MASH_SIDE), picked=STEW)]

    meal = eating_days(days, [])[TUESDAY]

    assert meal.sides == () and not meal.picked


# ───────── How much is made ─────────


def test_the_cooking_day_makes_a_side_for_the_days_that_eat_it_and_never_for_the_freezer():
    monday = _cooking(MONDAY, SLAW_SIDE, MASH_SIDE, extra_freezer_servings=3)
    days = [monday, _leftovers(TUESDAY, DaySide(SLAW_SIDE, True), DaySide(MASH_SIDE), servings=2)]
    eaters = eating_days(days, []).values()

    assert side_servings_made(monday.dinner, eaters) == {SLAW_SIDE: 5, MASH_SIDE: 3}
    planned_before = replace(monday.dinner, sides_for_freezer=True)
    assert side_servings_made(planned_before, eaters) == {SLAW_SIDE: 8, MASH_SIDE: 6}


def _stored(servings, lines, sides=()):
    lines = [SimpleNamespace(ingredient_id=i, amount=Decimal(a)) for i, a in lines]
    return SimpleNamespace(servings=servings, lines=lines, sides=sides)


def test_the_jerk_pork_example():
    """For 3 with coleslaw for 5 and mash for 3: Monday makes 10 servings of coleslaw and 3 of mash, Tuesday 3 mash."""
    sides = (MainSide(SLAW_SIDE, always=True, servings=5), MainSide(MASH_SIDE, always=True, servings=3))
    recipes = {
        JERK: _stored(3, [(SALT, 3)], sides),
        SLAW: _stored(1, [(CABBAGE, 100)]),
        MASH: _stored(1, [(POTATO, 200)]),
    }

    assert dinner_lines(recipes, JERK, 6, [SLAW_SIDE, MadeSide(MASH_SIDE, 3)]) == {SALT: 6, CABBAGE: 1000, POTATO: 600}
    # At 0 servings the main isn't cooked.
    assert dinner_lines(recipes, JERK, 0, [MadeSide(MASH_SIDE, 3)]) == {POTATO: 600}
    assert dinner_lines(recipes, JERK, 0, []) == {}


def test_a_plain_side_without_an_amount_is_bought_on_the_day_that_makes_it():
    recipes = {JERK: _stored(3, [(SALT, 3)], (MainSide(RICE_SIDE),))}

    assert unmeasured(recipes, JERK, [MadeSide(RICE_SIDE, 3)]) == [RICE]


def test_the_text_packs_are_kept_by_names_a_side_made_for_other_servings():
    def text(servings, *sides):
        return _signature(CookingDinner(uuid.uuid4(), MONDAY, JERK, servings, sides))

    assert text(6, SLAW_SIDE, MadeSide(RICE_SIDE, 3)) == f"{JERK}|6|i{RICE}@3,r{SLAW}"
    assert text(0, MadeSide(MASH_SIDE, 3)) == f"{JERK}|0|r{MASH}@3"


# ───────── How a day starts ─────────


def test_a_leftovers_day_eats_a_friendly_side_recipe_and_makes_the_others():
    recipe = _main(_always(SLAW_SIDE), _always(MASH_SIDE), _always(RICE_SIDE))
    days = [_cooking(MONDAY, SLAW_SIDE, MASH_SIDE, RICE_SIDE), _leftovers(TUESDAY, picked=None)]

    assert _start(recipe, days) == (DaySide(SLAW_SIDE, True), DaySide(MASH_SIDE), DaySide(RICE_SIDE))


def test_a_leftovers_day_starts_without_a_side_its_cooking_day_doesnt_have():
    recipe = _main(_always(SLAW_SIDE), _always(MASH_SIDE), _varied(RICE_SIDE))

    assert _start(recipe, [_cooking(MONDAY, MASH_SIDE), _leftovers(TUESDAY, picked=None)]) == (DaySide(MASH_SIDE),)


def test_a_friendly_varied_side_is_eaten_as_leftovers():
    recipe = _main(_varied(SLAW_SIDE), _varied(RICE_SIDE))

    assert _start(recipe, [_cooking(MONDAY, SLAW_SIDE), _leftovers(TUESDAY, picked=None)]) == (
        DaySide(SLAW_SIDE, True),
    )


def test_a_varied_side_made_that_day_is_picked_among_all_and_the_cooking_days_own_is_not_needed_already():
    recipe = _main(_varied(RICE_SIDE), _varied(BEANS_SIDE))
    days = [_cooking(MONDAY, RICE_SIDE), _leftovers(TUESDAY, picked=None)]

    # Rice is on the plan only through Monday's own varied side, so both are as likely.
    assert {_start(recipe, days, seed=seed) for seed in range(20)} == {(DaySide(RICE_SIDE),), (DaySide(BEANS_SIDE),)}

    # A stew with beans needs them already, so beans are reused.
    stew = Candidate(id=STEW, name="Gryta", cooking_minutes=30, ingredient_ids=frozenset({BEANS}))
    dinner = PlanDinnerFields(recipe_id=STEW, recipe_name="Gryta", servings=3)
    days = [*days, PlanDayFields(day=WEDNESDAY, dinner=dinner)]
    assert {_start(recipe, days, seed=seed, candidates=(stew,)) for seed in range(20)} == {(DaySide(BEANS_SIDE),)}


def test_a_varied_side_is_picked_among_those_that_fit_the_day_and_among_all_when_none_does():
    recipe = _main(_varied(MASH_SIDE), _varied(GRATIN_SIDE))
    days = [_cooking(MONDAY, GRATIN_SIDE), _leftovers(TUESDAY, picked=None)]

    def picks(limit):
        return {_start(recipe, days, limit=limit, seed=seed)[0].side for seed in range(20)}

    assert picks(30) == {MASH_SIDE}
    assert picks(10) == picks(None) == {MASH_SIDE, GRATIN_SIDE}


def test_a_freezer_day_makes_every_always_side_and_one_varied():
    recipe = _main(_always(SLAW_SIDE), _varied(RICE_SIDE))
    days = [PlanDayFields(day=TUESDAY, dinner=None, meals=(_box(),))]

    assert _start(recipe, days) == (DaySide(SLAW_SIDE), DaySide(RICE_SIDE))


@pytest.mark.parametrize(
    ("limit", "expected"),
    [
        (None, {(SLAW_SIDE, MASH_SIDE), (SLAW_SIDE, GRATIN_SIDE)}),
        (30, {(SLAW_SIDE, MASH_SIDE)}),
        (20, {(SLAW_SIDE,)}),
        (10, {()}),
    ],
)
def test_the_planners_ready_made_meals_go_without_the_sides_that_take_too_long(limit, expected):
    recipe = _main(_always(SLAW_SIDE), _varied(MASH_SIDE), _varied(GRATIN_SIDE))
    days = [PlanDayFields(day=TUESDAY, dinner=None, meals=(_box(),))]

    assert {tuple(s.side for s in _start(recipe, days, limit=limit, seed=seed)) for seed in range(20)} == expected


def test_a_freezer_day_the_household_chose_goes_without_no_side():
    recipe = _main(_always(SLAW_SIDE), _varied(GRATIN_SIDE))
    days = [PlanDayFields(day=TUESDAY, dinner=None)]
    chosen = eating_days(days, [_event(TUESDAY, meals=(_box(),))])[TUESDAY]

    sides = eating_sides(
        chosen,
        recipe,
        days=days,
        candidates={JERK: recipe},
        side_ingredient_ids=INGREDIENTS,
        side_recipes=SIDE_RECIPES,
        max_minutes=10,
        random=Random(1),
    )

    assert sides == (DaySide(SLAW_SIDE), DaySide(GRATIN_SIDE))


# ───────── When the cooking day changes ─────────


def test_only_a_replaced_varied_side_is_picked_again():
    recipe = _main(_always(MASH_SIDE), _varied(SLAW_SIDE), _varied(RICE_SIDE), _varied(BEANS_SIDE))
    eats = _leftovers(TUESDAY, DaySide(MASH_SIDE), DaySide(SLAW_SIDE, True))

    def on(*sides, day=eats):
        return [_cooking(MONDAY, *sides), day]

    def is_outdated(days):
        return outdated(eating_days(days, [])[TUESDAY], recipe)

    assert not is_outdated(on(MASH_SIDE, SLAW_SIDE))
    # Removed, not replaced: it comes back when the cooking day has it again.
    assert not is_outdated(on(MASH_SIDE))
    replaced = on(MASH_SIDE, RICE_SIDE)
    assert is_outdated(replaced)
    kept, picked = _start(recipe, replaced)
    assert kept == DaySide(MASH_SIDE)
    assert picked in {DaySide(SLAW_SIDE), DaySide(RICE_SIDE), DaySide(BEANS_SIDE)}
    # A side the day makes itself stays whatever the cooking day has.
    assert not is_outdated(on(RICE_SIDE, day=_leftovers(TUESDAY, DaySide(BEANS_SIDE))))


def test_another_recipe_or_none_picked_yet_starts_again():
    recipe = _main()

    for picked in (None, STEW):
        days = [_cooking(MONDAY), _leftovers(TUESDAY, picked=picked)]
        assert outdated(eating_days(days, [])[TUESDAY], recipe)


def test_what_a_leftovers_day_makes_counts_as_needed_for_the_other_days_sides():
    stew = Candidate(id=STEW, name="Gryta", cooking_minutes=30, sides=(_varied(RICE_SIDE), _varied(BEANS_SIDE)))
    dinner = PlanDinnerFields(recipe_id=STEW, recipe_name="Gryta", servings=3)
    days = [
        _cooking(MONDAY),
        _leftovers(TUESDAY, DaySide(BEANS_SIDE), DaySide(RICE_SIDE, True)),
        PlanDayFields(day=WEDNESDAY, dinner=dinner),
    ]

    picks = {
        pick_sides(days, [_main(), stew], side_recipes={}, random=Random(seed), only=[WEDNESDAY])[2].dinner.sides
        for seed in range(20)
    }

    assert picks == {(BEANS_SIDE,)}


# ───────── Time ─────────


@pytest.mark.parametrize(
    ("sides", "limit", "fits"),
    [
        ([], 5, True),
        ([_always(MASH_SIDE)], None, True),
        ([_always(MASH_SIDE)], 30, True),
        ([_always(MASH_SIDE)], 29, False),
        # Coleslaw is eaten as leftovers.
        ([_always(SLAW_SIDE)], 10, True),
        # A plain ingredient takes no time.
        ([_always(RICE_SIDE)], 1, True),
        ([_varied(MASH_SIDE), _varied(GRATIN_SIDE)], 30, True),
        ([_varied(MASH_SIDE), _varied(GRATIN_SIDE)], 20, False),
        ([_varied(SLAW_SIDE)], 10, True),
        ([_varied(SLAW_SIDE), _varied(GRATIN_SIDE)], 10, False),
    ],
)
def test_whether_a_day_has_time_for_the_sides_its_leftovers_would_need(sides, limit, fits):
    recipe = _main(*sides)

    assert SIDE_RECIPES.fit_leftovers(recipe, limit) is fits


def _rules(**limits) -> Rules:
    return Rules(
        max_cooking_minutes=dict.fromkeys(WEEKDAYS) | limits,
        protein_gap_days=0,
        protein_family_gap_days=0,
        recipe_gap_days=0,
        favourite_recipe_gap_days=0,
        always_make_leftovers=True,
    )


def _propose(recipe, days, **fields):
    return propose(
        days,
        [recipe],
        rules=_rules(),
        history=History(),
        servings=3,
        random=Random(1),
        side_recipes=SIDE_RECIPES,
        **fields,
    )


def test_the_planner_skips_a_day_without_time_for_the_sides():
    recipe = _main(_always(MASH_SIDE), leftover_friendly=True)
    # The main takes 30 minutes, so Tuesday can't cook it either.
    days = [DayRules(MONDAY, None), DayRules(TUESDAY, 20), DayRules(WEDNESDAY, None)]

    monday, tuesday, wednesday = _propose(recipe, days)

    assert monday.dinner is not None
    assert tuesday.leftovers_of is None and tuesday.no_suitable_option is not None
    assert wednesday.leftovers_of == MONDAY


def test_ready_made_meals_are_given_to_a_day_without_time_for_their_sides():
    recipe = _main(_always(SLAW_SIDE))
    box = ReadyMeal(id=uuid.uuid4(), recipe_id=JERK, recipe_name="Jerk Pork", servings=3, added_on=date(2026, 11, 1))

    [day] = _propose(recipe, [DayRules(MONDAY, 5)], ready=ReadyStock([box]))

    assert day.meals and day.no_suitable_option is None


def test_the_longest_side_the_day_makes_breaks_the_time_rule():
    ordinary, limited = DayRules(TUESDAY, 20), DayRules(TUESDAY, 20, limited_time=True)
    sides = [RICE_SIDE, SLAW_SIDE, MASH_SIDE, GRATIN_SIDE]

    assert broken_by_sides(sides, ordinary, SIDE_RECIPES) == (SideTimeReason(WeekdayTimeReason(20), GRATIN, 60),)
    assert broken_by_sides(sides[:3], limited, SIDE_RECIPES) == (SideTimeReason(LimitedTimeReason(20), MASH, 30),)
    assert broken_by_sides(sides[:2], ordinary, SIDE_RECIPES) == ()
    assert broken_by_sides(sides, DayRules(TUESDAY, None), SIDE_RECIPES) == ()


# ── The days without a dinner, for the calendar (#363) ──


async def test_the_days_without_a_dinner_are_exactly_those_the_plan_shows_without_one():
    days = [MONDAY + timedelta(days=n) for n in range(8)]
    planned = (
        PlanDayFields(day=days[0], dinner=None),  # before today
        _cooking(days[1]),
        _leftovers(days[2], of=days[1]),
        PlanDayFields(day=days[3], dinner=None, emptied_by_hand=True),
        _leftovers(days[4], of=days[3]),  # its cooking day was emptied
        PlanDayFields(day=days[5], dinner=None, no_suitable_option=()),
        _cooking(days[6]),  # an event decides the day
        PlanDayFields(day=days[7], dinner=None),  # ready-made meals
    )
    events = [_event(days[6], kind="noDinner"), _event(days[7], meals=(_box(),))]
    plan = StoredPlan(id=uuid.uuid4(), first_day=days[0], last_day=days[7], status="active", days=planned)
    plans, event_repo, recipes, ingredients = MagicMock(), MagicMock(), MagicMock(), MagicMock()
    plans.find_current = AsyncMock(return_value=plan)
    plans.get_hand = AsyncMock(return_value=None)
    event_repo.list_between = AsyncMock(return_value=events)
    recipes.list_for_household = AsyncMock(return_value=[])
    ingredients.list_for_household = AsyncMock(return_value=[])
    service = PlanService(plans, recipes, MagicMock(), ingredients, MagicMock(), event_repo, MagicMock())

    found = await service.not_cooking_days("org_1", days[1])

    assert found.without_dinner == (days[3], days[4], days[5], days[6])
    assert [dinner.day for dinner in found.eaten] == [days[2], days[7]]
    shown = to_model(plan, events)
    assert found.without_dinner == tuple(d.date for d in shown.days if d.dinner is None and d.date >= days[1])

    plans.find_current = AsyncMock(return_value=None)
    assert await service.not_cooking_days("org_1", days[1]) == NotCookingDays()
