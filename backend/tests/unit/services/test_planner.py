"""The planner on its own: one dinner per day, the rules that can leave a day empty, the No suitable option flag, and
each dinner's side, and the days' events."""

import uuid
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from random import Random

import pytest

from app.repositories.protocols import (
    IngredientSideFields,
    LimitedTimeReason,
    MainSide,
    PlanDayFields,
    PlanDinnerFields,
    ProteinFamilyGapReason,
    ProteinGapReason,
    ReadyMeal,
    RecipeGapReason,
    RecipeSideFields,
    SpecialReason,
    StoredEvent,
    WeekdayTimeReason,
)
from app.services.planner import (
    COOK,
    LEFTOVERS,
    NONE,
    Candidate,
    DayRules,
    Freshness,
    History,
    MissingTagReason,
    Planned,
    Rules,
    Shopping,
    SideRecipes,
    SpecialRecipeReason,
    broken_rules,
    days_of,
    event_rules,
    nearby_of,
    pick_sides,
    prefer_fresh,
    propose,
    rank,
    weekday_rules,
)
from app.services.ready_meals import ReadyStock
from app.weekdays import WEEKDAYS

BACON = uuid.UUID("00000000-0000-4000-8000-0000000000b1")
PORK_LOIN = uuid.UUID("00000000-0000-4000-8000-0000000000b2")
CHICKEN = uuid.UUID("00000000-0000-4000-8000-0000000000b3")
PORK_FAMILY = uuid.UUID("00000000-0000-4000-8000-0000000000f1")
POULTRY_FAMILY = uuid.UUID("00000000-0000-4000-8000-0000000000f2")


def _recipe(number: int, name: str, *, minutes=30, tags=(), protein=None, family=None) -> Candidate:
    return Candidate(
        id=uuid.UUID(f"00000000-0000-4000-8000-{number:012d}"),
        name=name,
        cooking_minutes=minutes,
        special_tags=tags,
        protein_id=protein,
        family_id=family,
    )


PORK = _recipe(1, "Fläskfilé")
TACOS = _recipe(2, "Tacos")
SOUP = _recipe(3, "Soppa")

# 14 December 2026 is a Monday.
MONDAY = date(2026, 12, 14)


def _rules(*, recipe_gap=14, favourite_gap=14, protein_gap=0, family_gap=0, limits=None) -> Rules:
    return Rules(
        max_cooking_minutes=dict.fromkeys(WEEKDAYS) | (limits or {}),
        protein_gap_days=protein_gap,
        protein_family_gap_days=family_gap,
        recipe_gap_days=recipe_gap,
        favourite_recipe_gap_days=favourite_gap,
    )


def _plan(days, candidates, *, history=None, servings=4, seed=1, kept=(), **rules):
    """`days` are dates, made ordinary days with their weekday's limit, or DayRules as they are."""
    rules = _rules(**rules)
    if days and isinstance(days[0], date):
        days = weekday_rules(days, rules)
    return propose(
        days,
        candidates,
        rules=rules,
        history=history or History(),
        servings=servings,
        random=Random(seed),
        kept=kept,
    )


def _names(proposed):
    return [day.dinner.recipe_name if day.dinner else None for day in proposed]


def _days(count: int, first: date = MONDAY) -> list[date]:
    return days_of(first, date.fromordinal(first.toordinal() + count - 1))


def test_days_of_includes_both_ends():
    assert days_of(date(2026, 12, 30), date(2027, 1, 2)) == [
        date(2026, 12, 30),
        date(2026, 12, 31),
        date(2027, 1, 1),
        date(2027, 1, 2),
    ]
    assert days_of(date(2026, 12, 14), date(2026, 12, 14)) == [date(2026, 12, 14)]


def test_each_day_gets_a_dinner_at_the_servings_while_recipes_last():
    proposed = _plan(_days(3), [PORK, TACOS, SOUP], servings=6)

    assert [day.day for day in proposed] == _days(3)
    assert sorted(_names(proposed)) == ["Fläskfilé", "Soppa", "Tacos"]
    assert {day.dinner.servings for day in proposed} == {6}
    assert {day.dinner.recipe_id for day in proposed} == {PORK.id, TACOS.id, SOUP.id}
    assert {day.no_suitable_option for day in proposed} == {None}


def test_a_recipe_does_not_return_within_the_gap_and_the_empty_day_is_flagged():
    proposed = _plan(_days(5), [PORK, TACOS], recipe_gap=3)

    names = _names(proposed)
    assert sorted(names[:2]) == ["Fläskfilé", "Tacos"]
    assert names[2] is None
    assert proposed[2].no_suitable_option == (RecipeGapReason(),)
    # Day 4 is three days after day 1, so day 1's recipe may come back; day 5 likewise for day 2's.
    assert names[3] == names[0]
    assert names[4] == names[1]


def test_the_recipe_gap_looks_back_before_the_period():
    # Pork was planned on 4 December: with a 14-day gap it may come back on 18 December at the earliest.
    history = History(recipes={PORK.id: date(2026, 12, 4)})
    proposed = _plan(_days(5), [PORK], history=history)

    assert _names(proposed) == [None, None, None, None, "Fläskfilé"]


def test_a_gap_of_zero_allows_the_same_recipe_every_day():
    proposed = _plan(_days(3), [PORK], recipe_gap=0)

    assert _names(proposed) == ["Fläskfilé"] * 3


def test_no_recipes_gives_flagged_days_without_reasons():
    proposed = _plan(_days(2), [])

    assert [day.dinner for day in proposed] == [None, None]
    assert [day.no_suitable_option for day in proposed] == [(), ()]


def test_the_same_seed_gives_the_same_plan():
    days = _days(7)
    candidates = [PORK, TACOS, SOUP]

    assert _plan(days, candidates, recipe_gap=1, seed=7) == _plan(days, candidates, recipe_gap=1, seed=7)


# ───────── Weekday time ─────────


def test_a_recipe_longer_than_the_weekday_limit_is_not_planned_that_weekday():
    quick = _recipe(4, "Omelett", minutes=15)
    slow = _recipe(5, "Gryta", minutes=90)
    # Monday allows 20 minutes, Tuesday 90, and Wednesday has no limit.
    proposed = _plan(_days(3), [quick, slow], recipe_gap=0, limits={"monday": 20, "tuesday": 90}, seed=3)

    assert proposed[0].dinner.recipe_name == "Omelett"
    assert proposed[0].no_suitable_option is None


def test_a_recipe_exactly_at_the_limit_passes():
    proposed = _plan(_days(1), [_recipe(4, "Lagom", minutes=30)], limits={"monday": 30})

    assert _names(proposed) == ["Lagom"]


def test_a_day_no_recipe_is_quick_enough_for_names_the_weekday_limit():
    proposed = _plan(_days(2), [PORK, TACOS], limits={"monday": 20}, recipe_gap=0)

    assert proposed[0].dinner is None
    assert proposed[0].no_suitable_option == (WeekdayTimeReason(max_minutes=20),)
    assert proposed[1].dinner is not None


# ───────── Protein gaps ─────────


def test_the_exact_protein_gap_spaces_recipes_with_the_same_main_protein():
    carbonara = _recipe(4, "Carbonara", protein=BACON, family=PORK_FAMILY)
    pea_soup = _recipe(5, "Ärtsoppa", protein=BACON, family=PORK_FAMILY)
    proposed = _plan(_days(8), [carbonara, pea_soup], recipe_gap=0, protein_gap=7)

    assert proposed[0].dinner is not None
    # Days 2–7 are within 7 days of bacon on day 1; day 8 is 7 days later, so bacon may come back.
    assert [day.dinner for day in proposed[1:7]] == [None] * 6
    assert {day.no_suitable_option for day in proposed[1:7]} == {(ProteinGapReason(ingredient_ids=(BACON,)),)}
    assert proposed[7].dinner is not None


def test_the_family_gap_spaces_recipes_whose_main_proteins_share_a_family():
    carbonara = _recipe(4, "Carbonara", protein=BACON, family=PORK_FAMILY)
    loin = _recipe(5, "Fläskfilé", protein=PORK_LOIN, family=PORK_FAMILY)
    # Pork on Monday can come back on Wednesday with a 2-day family gap.
    proposed = _plan(_days(3), [carbonara, loin], recipe_gap=0, protein_gap=0, family_gap=2)

    assert proposed[0].dinner is not None
    assert proposed[1].dinner is None
    assert proposed[1].no_suitable_option == (ProteinFamilyGapReason(protein_family_ids=(PORK_FAMILY,)),)
    assert proposed[2].dinner is not None


def test_recipes_without_a_main_protein_skip_the_protein_gaps():
    carbonara = _recipe(4, "Carbonara", protein=BACON, family=PORK_FAMILY)
    veggie = _recipe(5, "Grönsakssoppa")
    history = History(proteins={BACON: MONDAY}, families={PORK_FAMILY: MONDAY})
    proposed = _plan(
        _days(3, date(2026, 12, 15)), [carbonara, veggie], history=history, recipe_gap=0, protein_gap=7, family_gap=7
    )

    assert _names(proposed) == ["Grönsakssoppa"] * 3


def test_the_protein_gaps_look_back_before_the_period():
    carbonara = _recipe(4, "Carbonara", protein=BACON, family=PORK_FAMILY)
    chicken = _recipe(5, "Kycklinggryta", protein=CHICKEN, family=POULTRY_FAMILY)
    # Bacon was eaten on 10 December and chicken on 13 December.
    history = History(proteins={BACON: date(2026, 12, 10), CHICKEN: date(2026, 12, 13)})
    proposed = _plan(_days(4), [carbonara, chicken], history=history, recipe_gap=0, protein_gap=7)

    assert proposed[0].dinner is None
    assert proposed[0].no_suitable_option == (ProteinGapReason(ingredient_ids=(BACON, CHICKEN)),)
    # Bacon may come back on the 17th, seven days after the 10th.
    assert _names(proposed)[3] == "Carbonara"


def test_a_day_lists_every_rule_that_ruled_a_candidate_out_in_the_api_order():
    slow = _recipe(4, "Gryta", minutes=90)
    carbonara = _recipe(5, "Carbonara", protein=BACON, family=PORK_FAMILY)
    loin = _recipe(6, "Fläskfilé", protein=PORK_LOIN, family=PORK_FAMILY)
    soup = _recipe(7, "Soppa")
    history = History(
        recipes={soup.id: date(2026, 12, 13)},
        proteins={BACON: date(2026, 12, 13)},
        families={PORK_FAMILY: date(2026, 12, 13)},
    )
    proposed = _plan(
        _days(1),
        [slow, carbonara, loin, soup],
        history=history,
        limits={"monday": 30},
        protein_gap=7,
        family_gap=2,
    )

    assert proposed[0].dinner is None
    assert proposed[0].no_suitable_option == (
        WeekdayTimeReason(max_minutes=30),
        ProteinGapReason(ingredient_ids=(BACON,)),
        ProteinFamilyGapReason(protein_family_ids=(PORK_FAMILY,)),
        RecipeGapReason(),
    )


def test_a_day_that_gets_a_dinner_is_not_flagged_even_when_some_candidates_break_rules():
    slow = _recipe(4, "Gryta", minutes=90)
    proposed = _plan(_days(1), [slow, TACOS], limits={"monday": 30})

    assert _names(proposed) == ["Tacos"]
    assert proposed[0].no_suitable_option is None


# ───────── Special tags ─────────


def test_a_recipe_with_a_special_tag_is_not_planned_on_an_ordinary_day():
    party = _recipe(4, "Hummer", tags=("Fest",))
    proposed = _plan(_days(2), [party, TACOS])

    assert _names(proposed) == ["Tacos", None]
    # Only Tacos was a candidate, so only the recipe gap ruled anything out.
    assert proposed[1].no_suitable_option == (RecipeGapReason(),)


def test_only_special_recipes_gives_flagged_days_without_reasons():
    proposed = _plan(_days(1), [_recipe(4, "Hummer", tags=("Fest",))])

    assert proposed[0].no_suitable_option == ()


def test_a_special_day_takes_only_recipes_with_its_tag_ignoring_case():
    party = _recipe(4, "Hummer", tags=("Fest",))
    crayfish = _recipe(5, "Kräftor", tags=("Kräftskiva",))
    proposed = _plan([DayRules(day=MONDAY, max_minutes=None, special_tag="fest")], [party, crayfish, TACOS])

    assert _names(proposed) == ["Hummer"]


def test_a_special_day_whose_tag_no_recipe_has_gets_only_the_special_reason():
    slow = _recipe(4, "Gryta", minutes=90)
    proposed = _plan([DayRules(day=MONDAY, max_minutes=30, special_tag="Kräftskiva")], [slow, TACOS])

    assert proposed[0].dinner is None
    assert proposed[0].no_suitable_option == (SpecialReason(tag="Kräftskiva"),)


def test_a_special_day_whose_tagged_recipes_break_rules_names_those_rules():
    party = _recipe(4, "Hummer", tags=("Fest",))
    history = History(recipes={party.id: date(2026, 12, 13)})
    proposed = _plan([DayRules(day=MONDAY, max_minutes=None, special_tag="Fest")], [party, TACOS], history=history)

    assert proposed[0].no_suitable_option == (RecipeGapReason(),)


def test_a_limited_time_day_names_its_own_limit_instead_of_the_weekdays():
    proposed = _plan([DayRules(day=MONDAY, max_minutes=20, limited_time=True)], [PORK, TACOS])

    assert proposed[0].no_suitable_option == (LimitedTimeReason(max_minutes=20),)


def test_a_limited_time_day_can_allow_more_than_the_weekday():
    slow = _recipe(4, "Gryta", minutes=90)
    proposed = _plan([DayRules(day=MONDAY, max_minutes=120, limited_time=True)], [slow], limits={"monday": 30})

    assert _names(proposed) == ["Gryta"]


# ───────── Sides ─────────

BROCCOLI = uuid.UUID("00000000-0000-4000-8000-0000000000b1")
RICE = uuid.UUID("00000000-0000-4000-8000-0000000000b2")
CABBAGE = uuid.UUID("00000000-0000-4000-8000-0000000000b3")
POTATO = uuid.UUID("00000000-0000-4000-8000-0000000000b4")
COLESLAW = uuid.UUID("00000000-0000-4000-8000-0000000000c1")
SIDE_RECIPES = {COLESLAW: frozenset({CABBAGE})}


def _with_sides(candidates, side_recipes=SIDE_RECIPES, seed=1):
    days = days_of(date(2026, 12, 14), date(2026, 12, 14) + timedelta(days=len(candidates) - 1))
    proposed = [
        PlanDayFields(day=day, dinner=PlanDinnerFields(recipe_id=recipe.id, recipe_name=recipe.name, servings=4))
        for day, recipe in zip(days, candidates, strict=True)
    ]
    return pick_sides(proposed, candidates, side_recipes=side_recipes, random=Random(seed))


def _sides(days):
    """Each day's one side, or None."""
    return [day.dinner.sides[0] if day.dinner and day.dinner.sides else None for day in days]


def test_a_dinner_without_preferred_sides_gets_none():
    assert _sides(_with_sides([PORK])) == [None]


def test_a_dinner_gets_one_of_its_sides():
    pork = replace(
        PORK,
        sides=(
            MainSide(IngredientSideFields(BROCCOLI)),
            MainSide(IngredientSideFields(RICE)),
        ),
    )

    for seed in range(20):
        assert _sides(_with_sides([pork], seed=seed))[0] in {side.side for side in pork.sides}


def test_a_side_that_reuses_an_ingredient_of_any_dinner_is_preferred():
    # Rice is on the tacos' lines, a day after the pork: the pork still prefers it over broccoli.
    pork = replace(
        PORK,
        ingredient_ids=frozenset({POTATO}),
        sides=(
            MainSide(IngredientSideFields(BROCCOLI)),
            MainSide(IngredientSideFields(RICE)),
        ),
    )
    tacos = replace(TACOS, ingredient_ids=frozenset({RICE}))

    for seed in range(20):
        assert _sides(_with_sides([pork, tacos], seed=seed)) == [IngredientSideFields(RICE), None]


def test_a_side_recipe_reuses_an_ingredient_on_one_of_its_lines():
    pork = replace(
        PORK,
        sides=(
            MainSide(IngredientSideFields(BROCCOLI)),
            MainSide(RecipeSideFields(COLESLAW)),
        ),
    )
    tacos = replace(TACOS, ingredient_ids=frozenset({CABBAGE}))

    for seed in range(20):
        assert _sides(_with_sides([pork, tacos], seed=seed))[0] == RecipeSideFields(COLESLAW)


def test_a_side_picked_for_an_earlier_day_counts_as_needed():
    # The pork can only have coleslaw. Then the tacos prefer cabbage, which the coleslaw brings, over broccoli.
    pork = replace(PORK, sides=(MainSide(RecipeSideFields(COLESLAW)),))
    tacos = replace(
        TACOS,
        sides=(
            MainSide(IngredientSideFields(BROCCOLI)),
            MainSide(IngredientSideFields(CABBAGE)),
        ),
    )

    for seed in range(20):
        assert _sides(_with_sides([pork, tacos], seed=seed)) == [
            RecipeSideFields(COLESLAW),
            IngredientSideFields(CABBAGE),
        ]


def test_without_a_reusing_side_any_of_them_can_be_picked():
    pork = replace(
        PORK,
        sides=(
            MainSide(IngredientSideFields(BROCCOLI)),
            MainSide(IngredientSideFields(RICE)),
        ),
    )

    picked = {_sides(_with_sides([pork], seed=seed))[0] for seed in range(30)}

    assert picked == {side.side for side in pork.sides}


def test_a_day_without_a_dinner_keeps_none():
    pork = replace(PORK, sides=(MainSide(IngredientSideFields(BROCCOLI)),))
    days = [PlanDayFields(day=date(2026, 12, 14), dinner=None)]

    assert pick_sides(days, [pork], side_recipes={}, random=Random(1)) == days


def _all_sides(days):
    return [day.dinner.sides if day.dinner else None for day in days]


def test_a_dinner_gets_every_always_served_side_and_one_varied_one():
    # The recipe lists the varied ones first; the always served ones still come first on the dinner.
    pork = replace(
        PORK,
        sides=(
            MainSide(IngredientSideFields(BROCCOLI)),
            MainSide(RecipeSideFields(COLESLAW), always=True, servings=5),
            MainSide(IngredientSideFields(RICE)),
            MainSide(IngredientSideFields(POTATO), always=True, amount=Decimal(400)),
        ),
    )

    for seed in range(20):
        [(first, second, varied)] = _all_sides(_with_sides([pork], seed=seed))
        assert (first, second) == (RecipeSideFields(COLESLAW), IngredientSideFields(POTATO))
        assert varied in (IngredientSideFields(BROCCOLI), IngredientSideFields(RICE))


def test_only_always_served_sides_need_no_random_pick():
    pork = replace(PORK, sides=(MainSide(RecipeSideFields(COLESLAW), always=True),))
    days = [PlanDayFields(day=MONDAY, dinner=PlanDinnerFields(recipe_id=PORK.id, recipe_name=PORK.name, servings=4))]
    random = Random(1)
    before = random.getstate()

    picked = pick_sides(days, [pork], side_recipes=SIDE_RECIPES, random=random)

    assert _all_sides(picked) == [(RecipeSideFields(COLESLAW),)]
    assert random.getstate() == before


def test_an_always_served_side_of_a_later_dinner_counts_as_needed_for_an_earlier_pick():
    # The tacos always have coleslaw, which brings cabbage, a day after the pork: the pork prefers cabbage.
    pork = replace(PORK, sides=(MainSide(IngredientSideFields(BROCCOLI)), MainSide(IngredientSideFields(CABBAGE))))
    tacos = replace(TACOS, sides=(MainSide(RecipeSideFields(COLESLAW), always=True),))

    for seed in range(20):
        assert _all_sides(_with_sides([pork, tacos], seed=seed)) == [
            (IngredientSideFields(CABBAGE),),
            (RecipeSideFields(COLESLAW),),
        ]


def test_the_same_seed_gives_the_same_sides():
    pork = replace(
        PORK,
        sides=(
            MainSide(IngredientSideFields(BROCCOLI)),
            MainSide(IngredientSideFields(RICE)),
            MainSide(RecipeSideFields(COLESLAW)),
        ),
    )

    assert _with_sides([pork], seed=7) == _with_sides([pork], seed=7)


# ───────── Events (#60) ─────────

TUESDAY, WEDNESDAY, THURSDAY = (MONDAY + timedelta(days=offset) for offset in (1, 2, 3))
QUICK = _recipe(4, "Snabbpasta", minutes=15)
CRAYFISH = _recipe(5, "Kräftor", tags=("Kräftskiva", "Fest"))


def _event(day, kind, **fields):
    return StoredEvent(id=uuid.uuid4(), day=day, kind=kind, note=None, **fields)


def test_a_days_events_change_its_rules():
    rules = _rules(limits={"monday": 45, "wednesday": 30})
    events = [
        _event(MONDAY, "moreServings", servings=8),
        _event(MONDAY, "limitedTime", max_minutes=90),
        _event(MONDAY, "special", tag="Fest"),
        _event(TUESDAY, "noDinner"),
        _event(WEDNESDAY, "needLeftovers", source_day=MONDAY),
        _event(WEDNESDAY, "moreServings", servings=2),
        _event(THURSDAY, "needLeftovers"),
        # An event outside the days asked for is left out.
        _event(MONDAY - timedelta(days=1), "noDinner"),
    ]

    assert event_rules([MONDAY, TUESDAY, WEDNESDAY, THURSDAY, THURSDAY + timedelta(days=1)], rules, events) == [
        # The event's limit replaces the weekday's, even when it is longer.
        DayRules(
            day=MONDAY, max_minutes=90, limited_time=True, special_tag="Fest", kind=COOK, servings=8, has_event=True
        ),
        DayRules(day=TUESDAY, max_minutes=None, kind=NONE, has_event=True),
        DayRules(day=WEDNESDAY, max_minutes=30, kind=LEFTOVERS, servings=2, has_event=True, leftovers_from=MONDAY),
        DayRules(day=THURSDAY, max_minutes=None, kind=NONE, has_event=True),
        DayRules(day=THURSDAY + timedelta(days=1), max_minutes=None),
    ]


def test_each_day_follows_its_events():
    days = [
        DayRules(day=MONDAY, max_minutes=20, limited_time=True, servings=8),
        DayRules(day=TUESDAY, max_minutes=None, kind=NONE),
        DayRules(day=WEDNESDAY, max_minutes=None, kind=LEFTOVERS, servings=2),
        DayRules(day=THURSDAY, max_minutes=None, special_tag="fest"),
    ]

    assert _plan(days, [PORK, QUICK, CRAYFISH]) == [
        PlanDayFields(day=MONDAY, dinner=PlanDinnerFields(recipe_id=QUICK.id, recipe_name="Snabbpasta", servings=8)),
        PlanDayFields(day=TUESDAY, dinner=None),
        PlanDayFields(day=WEDNESDAY, dinner=None, leftovers_servings=2),
        PlanDayFields(day=THURSDAY, dinner=PlanDinnerFields(recipe_id=CRAYFISH.id, recipe_name="Kräftor", servings=4)),
    ]


@pytest.mark.parametrize("in_the_plan", [True, False])
def test_a_day_an_event_takes_leftovers_from_never_becomes_a_leftovers_day(in_the_plan):
    stew = replace(PORK, leftover_friendly=True)
    rules = replace(_rules(recipe_gap=0), always_make_leftovers=True)
    days = weekday_rules([MONDAY, TUESDAY], rules)
    if in_the_plan:
        days.append(DayRules(day=WEDNESDAY, max_minutes=None, kind=LEFTOVERS, has_event=True, leftovers_from=TUESDAY))

    proposed = propose(
        days,
        [stew],
        rules=rules,
        history=History(),
        servings=4,
        random=Random(1),
        sources=() if in_the_plan else {TUESDAY},
    )

    assert _names(proposed)[:2] == [stew.name, stew.name]
    assert {day.leftovers_of for day in proposed} == {None}


def test_days_that_dont_cook_are_never_flagged_and_keep_the_default_servings():
    days = [
        DayRules(day=MONDAY, max_minutes=None, kind=NONE),
        DayRules(day=TUESDAY, max_minutes=None, kind=LEFTOVERS),
    ]

    assert _plan(days, [], servings=5) == [
        PlanDayFields(day=MONDAY, dinner=None),
        PlanDayFields(day=TUESDAY, dinner=None, leftovers_servings=5),
    ]


def test_a_day_proposed_again_keeps_the_gaps_to_kept_days_on_both_sides():
    bacon_wraps = _recipe(6, "Baconwraps", protein=BACON, family=PORK_FAMILY)
    carbonara = _recipe(7, "Carbonara", protein=BACON, family=PORK_FAMILY)
    # Tuesday is proposed again between a kept Monday (pork) and a kept Thursday (bacon wraps).
    kept = [
        Planned(day=MONDAY, recipe_id=PORK.id),
        Planned(day=THURSDAY, recipe_id=bacon_wraps.id, protein_id=BACON, family_id=PORK_FAMILY),
    ]

    proposed = _plan([TUESDAY], [PORK, carbonara, SOUP], kept=kept, recipe_gap=3, protein_gap=3)
    assert _names(proposed) == ["Soppa"]

    # The later day's bacon rules carbonara out, and the earlier day's pork rules itself out.
    assert _plan([TUESDAY], [PORK, carbonara], kept=kept, recipe_gap=3, protein_gap=3) == [
        PlanDayFields(
            day=TUESDAY,
            dinner=None,
            no_suitable_option=(ProteinGapReason(ingredient_ids=(BACON,)), RecipeGapReason()),
        )
    ]


def test_only_the_days_proposed_again_get_a_new_side_and_kept_sides_count_as_needed():
    broccoli, rice = (IngredientSideFields(ingredient_id=uuid.uuid4()) for _ in range(2))
    stew = replace(_recipe(8, "Gryta"), sides=(MainSide(rice), MainSide(broccoli)))
    fish = replace(_recipe(9, "Fisk"), sides=(MainSide(rice), MainSide(broccoli)))
    days = [
        PlanDayFields(
            day=MONDAY, dinner=PlanDinnerFields(recipe_id=stew.id, recipe_name="Gryta", servings=4, sides=(broccoli,))
        ),
        PlanDayFields(day=TUESDAY, dinner=PlanDinnerFields(recipe_id=fish.id, recipe_name="Fisk", servings=4)),
        PlanDayFields(day=WEDNESDAY, dinner=None, leftovers_servings=4),
    ]

    for seed in range(5):
        with_sides = pick_sides(days, [stew, fish], side_recipes={}, random=Random(seed), only=[TUESDAY, WEDNESDAY])
        assert with_sides[0] == days[0]
        assert with_sides[1].dinner.sides == (broccoli,)
        assert with_sides[2] == days[2]


# ───────── The rules one recipe would break (the empty-slot picker) ─────────

BACON_PASTA = _recipe(11, "Baconpasta", minutes=45, protein=BACON, family=PORK_FAMILY)
PORK_STEW = _recipe(12, "Fläskgryta", protein=PORK_LOIN, family=PORK_FAMILY)
CRAYFISH = _recipe(13, "Kräftor", tags=("Kräftor", "Fest"))
WEDNESDAY = MONDAY + timedelta(days=2)


def _planned(day: date, recipe: Candidate) -> Planned:
    return Planned(day, recipe.id, recipe.protein_id, recipe.family_id)


def _broken(recipe, day=None, planned=(), **rules):
    day = day or DayRules(day=WEDNESDAY, max_minutes=None)
    return broken_rules(recipe, day, _rules(**rules), nearby_of(day.day, planned), SideRecipes())


def test_a_recipe_that_passes_every_rule_breaks_none():
    assert _broken(PORK) == ()


def test_broken_rules_come_in_the_apis_order_and_name_the_recipes_own_protein_and_family():
    day = DayRules(day=WEDNESDAY, max_minutes=30)
    planned = [_planned(MONDAY, BACON_PASTA)]

    broken = _broken(BACON_PASTA, day, planned, protein_gap=7, family_gap=3)

    assert broken == (
        WeekdayTimeReason(max_minutes=30),
        ProteinGapReason(ingredient_ids=(BACON,)),
        ProteinFamilyGapReason(protein_family_ids=(PORK_FAMILY,)),
        RecipeGapReason(),
    )


def test_a_limited_time_day_names_its_event_rather_than_the_weekday():
    day = DayRules(day=WEDNESDAY, max_minutes=20, limited_time=True)

    assert _broken(PORK, day) == (LimitedTimeReason(max_minutes=20),)


def test_a_special_recipe_on_an_ordinary_day_breaks_the_special_rule_with_its_tags():
    assert _broken(CRAYFISH) == (SpecialRecipeReason(tags=("Kräftor", "Fest")),)


def test_a_recipe_without_a_special_days_tag_breaks_the_missing_tag_rule():
    day = DayRules(day=WEDNESDAY, max_minutes=None, special_tag="kräftor")

    assert _broken(PORK, day) == (MissingTagReason(tag="kräftor"),)
    assert _broken(CRAYFISH, day) == ()


def test_the_gaps_look_both_ways_from_the_day():
    friday = WEDNESDAY + timedelta(days=2)
    later = [_planned(friday, PORK_STEW)]

    # Pork two days later: the family is back too soon with a gap of 3, and not with a gap of 2.
    assert _broken(BACON_PASTA, planned=later, family_gap=3, recipe_gap=0) == (
        ProteinFamilyGapReason(protein_family_ids=(PORK_FAMILY,)),
    )
    assert _broken(BACON_PASTA, planned=later, family_gap=2, recipe_gap=0) == ()
    assert _broken(PORK_STEW, planned=later, recipe_gap=3) == (RecipeGapReason(),)
    assert _broken(PORK_STEW, planned=later, protein_gap=3, recipe_gap=0) == (
        ProteinGapReason(ingredient_ids=(PORK_LOIN,)),
    )


def test_the_nearest_day_decides_a_gap_whichever_side_it_is_on():
    planned = [_planned(WEDNESDAY - timedelta(days=10), PORK), _planned(WEDNESDAY + timedelta(days=1), PORK)]

    assert _broken(PORK, planned=planned, recipe_gap=2) == (RecipeGapReason(),)
    assert _broken(PORK, planned=list(reversed(planned)), recipe_gap=2) == (RecipeGapReason(),)


def test_the_day_itself_counts_for_no_gap():
    assert _broken(PORK, planned=[_planned(WEDNESDAY, PORK)], recipe_gap=14) == ()


def test_a_recipe_without_a_main_protein_skips_both_protein_gaps():
    planned = [_planned(MONDAY, TACOS)]

    assert _broken(SOUP, planned=planned, protein_gap=7, family_gap=7) == ()


def test_rank_puts_the_fewest_broken_rules_first_and_keeps_the_given_order_among_equals():
    day = DayRules(day=WEDNESDAY, max_minutes=30)
    planned = [_planned(MONDAY, BACON_PASTA)]
    rules = _rules(recipe_gap=14, family_gap=3)

    ranked = rank(
        [BACON_PASTA, CRAYFISH, PORK_STEW, SOUP, TACOS],
        day,
        rules=rules,
        nearby=nearby_of(day.day, planned),
        side_recipes=SideRecipes(),
    )

    assert [(recipe.name, len(broken)) for recipe, broken in ranked] == [
        ("Soppa", 0),
        ("Tacos", 0),
        ("Kräftor", 1),
        ("Fläskgryta", 1),
        ("Baconpasta", 3),
    ]


def test_a_limited_time_event_and_a_special_event_decide_the_rules_one_recipe_breaks():
    events = [
        StoredEvent(id=uuid.uuid4(), day=WEDNESDAY, kind="limitedTime", note=None, max_minutes=20),
        StoredEvent(id=uuid.uuid4(), day=WEDNESDAY, kind="special", note=None, tag="Kräftor"),
    ]
    [day] = event_rules([WEDNESDAY], _rules(limits={WEEKDAYS[WEDNESDAY.weekday()]: 60}), events)

    assert _broken(PORK, day) == (LimitedTimeReason(max_minutes=20), MissingTagReason(tag="Kräftor"))
    assert _broken(CRAYFISH, day) == (LimitedTimeReason(max_minutes=20),)


# ───────── fresh-first ordering (#23) ─────────

# The big shop is Monday 14 December and the weekly shop is Saturday 19th, so Monday is 0 days after shopping, Friday
# 4, Saturday 0 again.
SHOPPING = Shopping(big_day=MONDAY, weekly_weekday=5)
FRIDAY = MONDAY + timedelta(days=4)
SATURDAY = MONDAY + timedelta(days=5)
EARLY_LATE = Freshness(early_max_days=2, late_min_days=4)
FRESH_STEW = replace(_recipe(11, "Gryta"), has_fresh=True)
DRY_PASTA = _recipe(12, "Pasta")
FRESH_SALAD = replace(_recipe(13, "Sallad"), has_fresh=True)


def _propose_day(day: date, candidates, *, seed=1, history=None, shopping=SHOPPING, freshness=EARLY_LATE):
    rules = _rules()
    return propose(
        weekday_rules([day], rules),
        candidates,
        rules=rules,
        history=history or History(),
        servings=4,
        random=Random(seed),
        shopping=shopping,
        freshness=freshness,
    )


def test_the_big_shop_is_the_last_big_weekday_on_or_before_the_first_day_but_not_before_today():
    # Wednesday 16 December, with the big shop on Saturdays: the 12th, but a plan that starts today shops today.
    wednesday = date(2026, 12, 16)
    started = Shopping.of_plan(wednesday, date(2026, 12, 17), big_weekday=5, weekly_weekday=5)
    starting = Shopping.of_plan(wednesday, wednesday, big_weekday=5, weekly_weekday=5)
    later = Shopping.of_plan(date(2026, 12, 19), wednesday, big_weekday=5, weekly_weekday=5)

    assert started.big_day == date(2026, 12, 12)
    assert starting.big_day == wednesday
    assert later.big_day == date(2026, 12, 19)


def test_days_since_counts_from_the_latest_shopping_day_and_is_none_before_the_big_shop():
    assert [SHOPPING.days_since(day) for day in _days(8)] == [0, 1, 2, 3, 4, 0, 1, 2]
    assert SHOPPING.days_since(MONDAY - timedelta(days=1)) is None


def test_the_first_weekly_shop_is_after_the_big_one_never_on_it():
    # Big shop on a Saturday, weekly shop on Saturdays: the next one is a week later, not the same day twice.
    shopping = Shopping(big_day=date(2026, 12, 12), weekly_weekday=5)

    assert [shopping.days_since(date(2026, 12, 12) + timedelta(days=offset)) for offset in (0, 6, 7, 13, 14)] == [
        0,
        6,
        0,
        6,
        0,
    ]


@pytest.mark.parametrize(("early", "late"), [(-1, 3), (3, 3), (4, 3)])
def test_the_freshness_windows_must_leave_the_late_window_after_the_early_one(early, late):
    with pytest.raises(ValueError, match="late_min_days"):
        Freshness(early_max_days=early, late_min_days=late)


def test_by_default_every_day_of_a_weekly_cycle_prefers_fresh_recipes():
    freshness = Freshness()

    assert {freshness.tier(FRESH_STEW, day, SHOPPING) for day in _days(40)} == {0}
    assert {freshness.tier(DRY_PASTA, day, SHOPPING) for day in _days(40)} == {1}


def test_a_day_without_shopping_days_or_before_the_big_shop_has_no_preference():
    day = MONDAY - timedelta(days=1)

    assert EARLY_LATE.tier(DRY_PASTA, MONDAY, None) == 0
    assert EARLY_LATE.tier(DRY_PASTA, day, SHOPPING) == 0
    assert EARLY_LATE.tier(FRESH_STEW, day, SHOPPING) == 0


def test_just_after_shopping_a_recipe_with_fresh_ingredients_is_picked_and_late_in_the_week_one_without():
    for seed in range(10):
        assert _names(_propose_day(MONDAY, [DRY_PASTA, FRESH_STEW], seed=seed)) == ["Gryta"]
        assert _names(_propose_day(SATURDAY, [DRY_PASTA, FRESH_STEW], seed=seed)) == ["Gryta"]
        assert _names(_propose_day(FRIDAY, [DRY_PASTA, FRESH_STEW], seed=seed)) == ["Pasta"]


def test_between_the_windows_there_is_no_preference():
    thursday = MONDAY + timedelta(days=3)

    picked = {_names(_propose_day(thursday, [DRY_PASTA, FRESH_STEW], seed=seed))[0] for seed in range(20)}

    assert picked == {"Pasta", "Gryta"}


def test_the_pick_is_still_random_among_the_recipes_the_day_prefers():
    picked = {_names(_propose_day(MONDAY, [DRY_PASTA, FRESH_STEW, FRESH_SALAD], seed=seed))[0] for seed in range(20)}

    assert picked == {"Gryta", "Sallad"}


def test_freshness_only_ranks_so_a_day_keeps_a_dinner_when_only_the_other_kind_passes():
    assert _names(_propose_day(MONDAY, [DRY_PASTA])) == ["Pasta"]
    assert _names(_propose_day(FRIDAY, [FRESH_STEW])) == ["Gryta"]


def test_a_preferred_recipe_that_breaks_a_rule_loses_to_one_that_passes():
    # Gryta was planned yesterday, within the 14-day gap, so Pasta is the only one that passes on the early Monday.
    history = History(recipes={FRESH_STEW.id: MONDAY - timedelta(days=1)})

    assert _names(_propose_day(MONDAY, [DRY_PASTA, FRESH_STEW], history=history)) == ["Pasta"]


def test_freshness_never_unflags_a_day_where_nothing_passes():
    history = History(recipes={FRESH_STEW.id: MONDAY - timedelta(days=1), DRY_PASTA.id: MONDAY - timedelta(days=1)})

    [day] = _propose_day(MONDAY, [DRY_PASTA, FRESH_STEW], history=history)

    assert day.dinner is None and day.no_suitable_option is not None


def test_without_shopping_days_the_planner_picks_as_before():
    with_shopping = _propose_day(MONDAY, [DRY_PASTA, FRESH_STEW, FRESH_SALAD], shopping=None)
    plain = _plan([MONDAY], [DRY_PASTA, FRESH_STEW, FRESH_SALAD])

    assert with_shopping == plain


def test_prefer_fresh_only_narrows_the_list_in_the_order_given():
    assert prefer_fresh([DRY_PASTA, FRESH_STEW, FRESH_SALAD], MONDAY, shopping=SHOPPING, freshness=EARLY_LATE) == [
        FRESH_STEW,
        FRESH_SALAD,
    ]
    assert prefer_fresh([DRY_PASTA], MONDAY, shopping=SHOPPING, freshness=EARLY_LATE) == [DRY_PASTA]
    assert prefer_fresh([], MONDAY, shopping=SHOPPING, freshness=EARLY_LATE) == []


def test_rank_puts_broken_rules_first_then_the_freshness_the_day_prefers_then_the_given_order():
    day = DayRules(day=MONDAY, max_minutes=30)
    slow_fresh = replace(_recipe(14, "Bakad", minutes=90), has_fresh=True)
    candidates = [DRY_PASTA, slow_fresh, FRESH_STEW, FRESH_SALAD]

    early = rank(
        candidates,
        day,
        rules=_rules(),
        nearby=nearby_of(day.day, []),
        side_recipes=SideRecipes(),
        shopping=SHOPPING,
        freshness=EARLY_LATE,
    )
    late_day = replace(day, day=FRIDAY)
    late = rank(
        candidates,
        late_day,
        rules=_rules(),
        nearby=nearby_of(FRIDAY, []),
        side_recipes=SideRecipes(),
        shopping=SHOPPING,
        freshness=EARLY_LATE,
    )

    assert [recipe.name for recipe, _ in early] == ["Gryta", "Sallad", "Pasta", "Bakad"]
    assert [recipe.name for recipe, _ in late] == ["Pasta", "Gryta", "Sallad", "Bakad"]


class _Stock:
    """A stand-in for the running freezer stock: each recipe's coverage by id, and what was claimed."""

    def __init__(self, coverage: dict) -> None:
        self._coverage = coverage
        self.claimed: list = []

    def coverage(self, recipe_id, servings: int) -> str:
        return self._coverage.get(recipe_id, "none")

    def fit(self, recipe_id, servings: int) -> int | None:
        return None

    def claim(self, recipe_id, servings: int) -> None:
        self.claimed.append(recipe_id)


def test_freezer_coverage_ranks_above_freshness_and_freshness_decides_among_equally_covered_recipes():
    rules = _rules()
    for seed in range(10):
        covered_dry = _Stock({DRY_PASTA.id: "full"})
        equal = _Stock({})
        # Pasta is fully covered by the freezer, so it beats the fresh recipes on an early day.
        [with_coverage] = propose(
            weekday_rules([MONDAY], rules),
            [DRY_PASTA, FRESH_STEW],
            rules=rules,
            history=History(),
            servings=4,
            random=Random(seed),
            freezer=covered_dry,
            shopping=SHOPPING,
            freshness=EARLY_LATE,
        )
        [without] = propose(
            weekday_rules([MONDAY], rules),
            [DRY_PASTA, FRESH_STEW],
            rules=rules,
            history=History(),
            servings=4,
            random=Random(seed),
            freezer=equal,
            shopping=SHOPPING,
            freshness=EARLY_LATE,
        )

        assert _names([with_coverage]) == ["Pasta"] and covered_dry.claimed == [DRY_PASTA.id]
        assert _names([without]) == ["Gryta"]


# ───────── Ready-made meals as the fallback (#239) ─────────


def _ready(*boxes):
    return ReadyStock(
        [
            ReadyMeal(
                id=uuid.UUID(f"00000000-0000-4000-8000-2{number:011d}"),
                recipe_id=recipe.id,
                recipe_name=recipe.name,
                servings=servings,
                added_on=date(2026, 11, number),
            )
            for number, recipe, servings in boxes
        ]
    )


def _propose_with_ready(days, candidates, ready, **rules):
    rules = _rules(**rules)
    return propose(
        days if not isinstance(days[0], date) else weekday_rules(days, rules),
        candidates,
        rules=rules,
        history=History(),
        servings=4,
        random=Random(1),
        ready=ready,
    )


def test_a_day_no_recipe_passes_eats_ready_made_meals_instead_of_being_flagged():
    day = DayRules(day=MONDAY, max_minutes=10, limited_time=True)
    proposed = _propose_with_ready([day], [PORK, TACOS], _ready((1, PORK, 4)))

    assert proposed[0].dinner is None
    assert proposed[0].no_suitable_option is None
    assert [meal.recipe_id for meal in proposed[0].meals] == [PORK.id]


def test_a_day_a_recipe_passes_gets_the_recipe_even_when_it_is_a_limited_time_day():
    day = DayRules(day=MONDAY, max_minutes=60, limited_time=True)
    proposed = _propose_with_ready([day], [PORK], _ready((1, PORK, 4)))

    assert proposed[0].dinner.recipe_id == PORK.id
    assert proposed[0].meals == ()


def test_without_boxes_that_cover_the_day_stays_flagged():
    day = DayRules(day=MONDAY, max_minutes=10, limited_time=True)

    assert _propose_with_ready([day], [PORK], _ready((1, PORK, 2)))[0].no_suitable_option == (
        LimitedTimeReason(max_minutes=10),
    )
    assert _propose_with_ready([day], [PORK], _ready())[0].no_suitable_option == (LimitedTimeReason(max_minutes=10),)
    assert propose([day], [PORK], rules=_rules(), history=History(), servings=4, random=Random(1))[
        0
    ].no_suitable_option == (LimitedTimeReason(max_minutes=10),)


def test_the_boxes_cover_the_days_own_servings():
    day = DayRules(day=MONDAY, max_minutes=10, limited_time=True, servings=6)

    assert _propose_with_ready([day], [PORK], _ready((1, PORK, 4)))[0].no_suitable_option is not None
    assert len(_propose_with_ready([day], [PORK], _ready((1, PORK, 4), (2, PORK, 2)))[0].meals) == 2


def test_a_box_is_given_to_one_day_only_and_the_oldest_day_first():
    days = [DayRules(day=MONDAY + timedelta(days=n), max_minutes=10, limited_time=True) for n in range(2)]

    proposed = _propose_with_ready(days, [PORK], _ready((1, PORK, 4)))

    assert len(proposed[0].meals) == 1
    assert proposed[1].meals == ()
    assert proposed[1].no_suitable_option is not None


def test_a_freezer_day_counts_for_no_gap_and_no_recipe():
    day = DayRules(day=MONDAY, max_minutes=10, limited_time=True)
    rest = [DayRules(day=MONDAY + timedelta(days=1), max_minutes=None)]

    proposed = _propose_with_ready([day, *rest], [PORK], _ready((1, PORK, 4)), recipe_gap=14)

    # The ready-made pork on Monday doesn't stop pork from being cooked on Tuesday.
    assert proposed[1].dinner.recipe_id == PORK.id


def test_ready_made_meals_of_other_recipes_than_the_days_candidates_are_not_given():
    sided = _recipe(9, "Sidorätt")
    special_day = DayRules(day=MONDAY, max_minutes=10, special_tag="Fest", limited_time=True)
    tagged = _recipe(8, "Tårta", tags=("Fest",))

    # An untagged recipe's box can't fill a special day; the tagged recipe's can.
    assert _propose_with_ready([special_day], [PORK, tagged], _ready((1, PORK, 4)))[0].meals == ()
    assert len(_propose_with_ready([special_day], [PORK, tagged], _ready((1, tagged, 4)))[0].meals) == 1
    # A recipe that isn't a candidate at all (a side) has no boxes the planner can use.
    assert _propose_with_ready([special_day], [PORK], _ready((1, sided, 4)))[0].meals == ()


def test_days_that_do_not_cook_never_get_boxes():
    no_dinner = DayRules(day=MONDAY, max_minutes=10, kind=NONE)

    assert _propose_with_ready([no_dinner], [PORK], _ready((1, PORK, 4)))[0].meals == ()


# ───────── Favourites and their own recipe gap (#328) ─────────

FAVOURITE = replace(TACOS, favourite=True)


def test_a_favourite_comes_back_after_the_favourite_gap_and_not_a_day_sooner():
    planned = [_planned(WEDNESDAY - timedelta(days=7), FAVOURITE)]
    assert _broken(FAVOURITE, planned=planned, favourite_gap=7) == ()
    assert _broken(FAVOURITE, planned=planned, favourite_gap=8) == (RecipeGapReason(),)

    six_days = [_planned(WEDNESDAY - timedelta(days=6), FAVOURITE)]
    assert _broken(FAVOURITE, planned=six_days, favourite_gap=7) == (RecipeGapReason(),)


@pytest.mark.parametrize("days", [-6, 6])
def test_the_favourite_gap_looks_both_ways(days):
    planned = [_planned(WEDNESDAY + timedelta(days=days), FAVOURITE)]

    assert _broken(FAVOURITE, planned=planned, favourite_gap=7) == (RecipeGapReason(),)
    assert _broken(FAVOURITE, planned=planned, favourite_gap=6) == ()


def test_a_recipe_that_is_no_favourite_keeps_the_recipe_gap():
    planned = [_planned(WEDNESDAY - timedelta(days=7), TACOS)]

    assert _broken(TACOS, planned=planned, recipe_gap=14, favourite_gap=0) == (RecipeGapReason(),)
    assert _broken(TACOS, planned=planned, recipe_gap=7, favourite_gap=30) == ()


def test_a_favourite_gap_longer_than_the_recipe_gap_applies_too():
    planned = [_planned(WEDNESDAY - timedelta(days=20), FAVOURITE)]

    assert _broken(FAVOURITE, planned=planned, recipe_gap=14, favourite_gap=30) == (RecipeGapReason(),)


@pytest.mark.parametrize("gap", ["recipe_gap", "favourite_gap", "protein_gap", "family_gap"])
def test_the_longest_gap_is_the_longest_of_all_four(gap):
    assert (
        _rules(**({"recipe_gap": 1, "favourite_gap": 1, "protein_gap": 1, "family_gap": 1} | {gap: 30})).longest_gap
        == 30
    )


def test_a_favourite_gap_of_zero_allows_it_on_consecutive_days_while_others_wait():
    assert _names(_plan(_days(3), [FAVOURITE], favourite_gap=0)) == ["Tacos"] * 3
    assert _names(_plan(_days(3), [TACOS], favourite_gap=0)) == ["Tacos", None, None]


def test_a_new_plan_spaces_a_favourite_by_the_favourite_gap_from_the_history_too():
    history = History()
    history.add(MONDAY - timedelta(days=1), FAVOURITE.id, None, None)

    proposed = _plan(_days(5), [FAVOURITE], history=history, favourite_gap=3)

    assert _names(proposed) == [None, None, "Tacos", None, None]
    assert proposed[0].no_suitable_option == (RecipeGapReason(),)


def test_the_protein_and_family_gaps_still_apply_to_a_favourite():
    favourite = replace(BACON_PASTA, favourite=True)
    yesterday = [_planned(WEDNESDAY - timedelta(days=1), favourite)]

    assert _broken(favourite, planned=yesterday, favourite_gap=0, protein_gap=7, family_gap=2) == (
        ProteinGapReason(ingredient_ids=(BACON,)),
        ProteinFamilyGapReason(protein_family_ids=(PORK_FAMILY,)),
    )
