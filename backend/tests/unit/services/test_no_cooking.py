"""Days without cooking (#343), in the planner on its own: what a day can have, what it gets first, and its rule."""

import uuid
from datetime import date, timedelta
from random import Random

from app.repositories.protocols import (
    DaySide,
    IngredientSideFields,
    MainSide,
    NoCookingReason,
    PlanDayFields,
    ReadyMeal,
    RecipeGapReason,
    RecipeSideFields,
    StoredEvent,
)
from app.services.leftovers import planner_eaters
from app.services.planner import (
    Candidate,
    Feeder,
    History,
    Rules,
    SideRecipes,
    broken_by_cooking,
    can_have,
    event_rules,
    pick_sides,
    propose,
    varied_without_cooking,
)
from app.services.ready_meals import ReadyStock
from app.weekdays import WEEKDAYS

MON = date(2026, 12, 14)
TUE, WED, THU = (MON + timedelta(days=offset) for offset in (1, 2, 3))

SLAW, MASH, CARROTS, SALAD, GRATIN = (RecipeSideFields(uuid.uuid4()) for _ in range(5))
CUCUMBER = IngredientSideFields(uuid.uuid4())
SIDES = SideRecipes(
    minutes={
        SLAW.recipe_id: 15,
        MASH.recipe_id: 30,
        CARROTS.recipe_id: 25,
        SALAD.recipe_id: 0,
        GRATIN.recipe_id: 50,
    },
    leftover_friendly=frozenset({SLAW.recipe_id, GRATIN.recipe_id}),
)
RULES = Rules(
    max_cooking_minutes=dict.fromkeys(WEEKDAYS),
    protein_gap_days=0,
    protein_family_gap_days=0,
    recipe_gap_days=2,
    favourite_recipe_gap_days=2,
)


def _main(name: str, *, minutes=40, friendly=True, freezable=False, always=(), varied=()) -> Candidate:
    return Candidate(
        id=uuid.uuid4(),
        name=name,
        cooking_minutes=minutes,
        leftover_friendly=friendly,
        freezable=freezable,
        sides=(*(MainSide(s, always=True) for s in always), *(MainSide(s, always=False) for s in varied)),
    )


def _event(day: date, kind: str = "noCooking", **fields) -> StoredEvent:
    return StoredEvent(day=day, kind=kind, note=None, id=uuid.uuid4(), **fields)


def _plan(days, mains, events, *, rules=RULES, seed=1, **more) -> dict[date, PlanDayFields]:
    proposed = propose(
        event_rules(days, rules, events),
        mains,
        rules=rules,
        history=History(),
        servings=4,
        random=Random(seed),
        side_recipes=SIDES,
        **more,
    )
    return {day.day: day for day in proposed}


def _box(recipe: Candidate, servings: int = 4) -> ReadyMeal:
    return ReadyMeal(
        id=uuid.uuid4(), recipe_id=recipe.id, recipe_name=recipe.name, servings=servings, added_on=date(2026, 12, 1)
    )


def test_the_parents_four_examples():
    jerk = _main("Jerk Pork", always=[SLAW, MASH])
    only_slaw = _main("Jerk Pork", always=[SLAW])
    cucumber = _main("Gryta", always=[CUCUMBER])
    varies = _main("Gryta", varied=[CARROTS, SALAD])

    fits = [SIDES.fit_without_cooking(recipe) for recipe in (jerk, only_slaw, cucumber, varies)]

    assert fits == [False, True, True, True]
    assert not SIDES.fit_without_cooking(_main("Gryta", varied=[CARROTS, MASH]))
    # A varied side that may be eaten as leftovers rules nothing out on its own, and next to one that can't it might.
    assert SIDES.fit_without_cooking(_main("Gryta", varied=[GRATIN]))
    mixed = _main("Gryta", varied=[GRATIN, CARROTS])
    assert not SIDES.fit_without_cooking(mixed)
    assert SIDES.fit_without_cooking(mixed, cooked=[GRATIN])


def test_a_day_eats_leftovers_whatever_the_setting_says_at_its_own_servings():
    stew = _main("Gryta")

    plan = _plan([MON, TUE], [stew], [_event(TUE), _event(TUE, "moreServings", servings=6)])

    assert plan[MON].dinner.recipe_id == stew.id
    assert (plan[TUE].leftovers_of, plan[TUE].leftovers_servings) == (MON, 6)


def test_the_day_before_prefers_a_recipe_whose_leftovers_the_day_can_eat():
    stew = _main("Gryta")
    others = [_main("Jerk Pork", always=[MASH]), _main("Stek", friendly=False), _main("Tacos", friendly=False)]

    for seed in range(20):
        plan = _plan([MON, TUE], [*others, stew], [_event(TUE)], seed=seed)
        assert plan[MON].dinner.recipe_id == stew.id
        assert plan[TUE].leftovers_of == MON


def test_a_day_two_days_later_is_fed_and_one_cooking_day_feeds_one_day():
    stew = _main("Gryta")

    plan = _plan([MON, TUE, WED], [stew], [_event(TUE, "noDinner"), _event(WED)])
    assert plan[WED].leftovers_of == MON

    both = _plan([MON, TUE, WED], [stew], [_event(TUE), _event(WED)])
    assert both[TUE].leftovers_of == MON
    assert both[WED].leftovers_of is None
    assert both[WED].no_suitable_option == (NoCookingReason(),)


def test_leftovers_then_ready_made_meals_then_a_recipe_without_cooking_then_nothing():
    stew, salad = _main("Gryta"), _main("Sallad", minutes=0, friendly=False)
    feeder = Feeder(MON, stew, ())
    boxes = [_box(stew)]
    event = [_event(TUE)]

    assert _plan([TUE], [stew, salad], event, feeders=[feeder], ready=ReadyStock(boxes))[TUE].leftovers_of == MON
    assert _plan([TUE], [stew, salad], event, ready=ReadyStock(boxes))[TUE].meals[0].id == boxes[0].id
    assert _plan([TUE], [stew, salad], event)[TUE].dinner.recipe_id == salad.id
    assert _plan([TUE], [stew], event)[TUE].no_suitable_option == (NoCookingReason(),)
    assert _plan([TUE], [], event)[TUE].no_suitable_option == (NoCookingReason(),)


def test_a_side_that_needs_cooking_rules_its_recipe_out_everywhere():
    jerk = _main("Jerk Pork", always=[SLAW, MASH])
    toast = _main("Toast", minutes=0, always=[MASH])
    event = [_event(TUE)]

    plan = _plan([TUE], [jerk, toast], event, feeders=[Feeder(MON, jerk, (SLAW, MASH))], ready=ReadyStock([_box(jerk)]))

    assert plan[TUE].no_suitable_option == (NoCookingReason(),)
    # Coleslaw is only leftovers when the day before made it: with ready-made meals the day would make it.
    slaw = _main("Jerk Pork", always=[SLAW])
    assert _plan([TUE], [slaw], event, ready=ReadyStock([_box(slaw)]))[TUE].meals == ()
    # A cooking day that goes without the mash can feed the day.
    assert _plan([TUE], [jerk], event, feeders=[Feeder(MON, jerk, (SLAW,))])[TUE].leftovers_of == MON


def test_the_nearest_feeder_goes_first_and_none_reaches_further_than_two_days():
    stew = _main("Gryta")
    feeders = [Feeder(MON, stew, ()), Feeder(TUE, stew, ())]

    assert _plan([WED], [], [_event(WED)], feeders=feeders)[WED].leftovers_of == TUE
    assert _plan([THU], [], [_event(THU)], feeders=[feeders[0]])[THU].leftovers_of is None


def test_the_sides_the_day_already_has_are_what_counts():
    jerk = _main("Jerk Pork", always=[SLAW, MASH])
    feeder = Feeder(MON, jerk, (SLAW, MASH))

    def fed(*sides: DaySide) -> bool:
        had = PlanDayFields(
            day=TUE, dinner=None, leftovers_servings=4, leftovers_of=MON, sides=sides, sides_recipe_id=jerk.id
        )
        return _plan([TUE], [], [_event(TUE)], feeders=[feeder], had={TUE: had})[TUE].leftovers_of == MON

    assert fed(DaySide(SLAW, leftovers=True), DaySide(MASH, leftovers=True))
    assert fed(DaySide(SLAW, leftovers=True))
    assert not fed(DaySide(SLAW, leftovers=True), DaySide(MASH))


def test_only_a_gap_that_ruled_out_something_the_day_could_have_is_a_reason():
    salad = _main("Sallad", minutes=0, friendly=False)
    stew = _main("Gryta", friendly=False)
    days = [_event(MON), _event(TUE)]

    assert _plan([MON, TUE], [salad, stew], days)[TUE].no_suitable_option == (NoCookingReason(), RecipeGapReason())
    # The stew was cooked the day before, but the day couldn't have had it anyway.
    assert _plan([MON, TUE], [stew], [_event(TUE)])[TUE].no_suitable_option == (NoCookingReason(),)


def test_the_weekdays_limit_is_not_a_reason_and_the_picker_only_has_what_the_day_can_have():
    [rules] = event_rules([TUE], RULES, [_event(TUE)])
    mains = [
        _main("Sallad", minutes=0),
        _main("Snabbt", minutes=1),
        _main("Med mos", minutes=0, always=[MASH]),
        _main("Varierat", minutes=0, varied=[CARROTS, SALAD]),
        _main("Bara varmt", minutes=0, varied=[CARROTS, GRATIN]),
    ]

    assert (rules.max_minutes, rules.side_minutes) == (None, 0)
    assert [main.name for main in mains if can_have(main, rules, SIDES)] == ["Sallad", "Varierat"]


def test_a_varied_side_is_picked_among_those_that_need_no_cooking():
    main = _main("Varierat", minutes=0, varied=[CARROTS, SALAD])
    day = _plan([TUE], [main], [_event(TUE)])[TUE]

    for seed in range(10):
        [picked] = pick_sides([day], [main], side_recipes={}, random=Random(seed), no_cooking=[TUE], side_times=SIDES)
        assert picked.dinner.sides == (SALAD,)
    kept, options = varied_without_cooking(main, [DaySide(CARROTS)], SIDES)
    assert (kept, options) == ([], [SALAD])
    assert varied_without_cooking(main, [DaySide(CARROTS, leftovers=True)], SIDES) is None
    assert varied_without_cooking(_main("Varmt", varied=[CARROTS]), [DaySide(CARROTS)], SIDES) is None


def test_the_rule_names_the_main_and_every_side_that_needs_cooking():
    assert broken_by_cooking([SALAD, CUCUMBER], SIDES) == ()
    assert broken_by_cooking([MASH, SALAD, CARROTS], SIDES) == (
        NoCookingReason(None, ((MASH.recipe_id, 30), (CARROTS.recipe_id, 25))),
    )
    assert broken_by_cooking([], SIDES, 20) == (NoCookingReason(20),)


def test_only_an_event_that_decides_the_day_takes_the_leftovers_from_it():
    stew = _main("Gryta")
    days = list(_plan([MON, TUE], [stew], [_event(TUE)]).values())

    def eats(*events: StoredEvent) -> bool:
        return bool(planner_eaters(days, events))

    assert eats()
    assert eats(_event(TUE))
    assert eats(_event(TUE), _event(TUE, "moreServings", servings=6))
    assert eats(_event(TUE, "moreServings", servings=6))
    assert eats(_event(TUE, "limitedTime", max_minutes=20), _event(TUE, "special", tag="Fest"))
    assert not eats(_event(TUE), _event(TUE, "needLeftovers", source_day=MON))
