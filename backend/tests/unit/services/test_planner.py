"""The planner on its own: one dinner per day, the rules that can leave a day empty, the No suitable option flag, and
each dinner's side, and the days' events."""

import uuid
from dataclasses import replace
from datetime import date, timedelta
from random import Random

from app.repositories.protocols import (
    IngredientSideFields,
    LimitedTimeReason,
    PlanDayFields,
    PlanDinnerFields,
    ProteinFamilyGapReason,
    ProteinGapReason,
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
    History,
    MissingTagReason,
    Planned,
    Rules,
    SpecialRecipeReason,
    broken_rules,
    days_of,
    event_rules,
    nearby_of,
    pick_sides,
    propose,
    rank,
    weekday_rules,
)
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


def _rules(*, recipe_gap=14, protein_gap=0, family_gap=0, limits=None) -> Rules:
    return Rules(
        max_cooking_minutes=dict.fromkeys(WEEKDAYS) | (limits or {}),
        protein_gap_days=protein_gap,
        protein_family_gap_days=family_gap,
        recipe_gap_days=recipe_gap,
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
    return [day.dinner.side if day.dinner else None for day in days]


def test_a_dinner_without_preferred_sides_gets_none():
    assert _sides(_with_sides([PORK])) == [None]


def test_a_dinner_gets_one_of_its_sides():
    pork = replace(PORK, sides=(IngredientSideFields(BROCCOLI), IngredientSideFields(RICE)))

    for seed in range(20):
        assert _sides(_with_sides([pork], seed=seed))[0] in pork.sides


def test_a_side_that_reuses_an_ingredient_of_any_dinner_is_preferred():
    # Rice is on the tacos' lines, a day after the pork: the pork still prefers it over broccoli.
    pork = replace(
        PORK, ingredient_ids=frozenset({POTATO}), sides=(IngredientSideFields(BROCCOLI), IngredientSideFields(RICE))
    )
    tacos = replace(TACOS, ingredient_ids=frozenset({RICE}))

    for seed in range(20):
        assert _sides(_with_sides([pork, tacos], seed=seed)) == [IngredientSideFields(RICE), None]


def test_a_side_recipe_reuses_an_ingredient_on_one_of_its_lines():
    pork = replace(PORK, sides=(IngredientSideFields(BROCCOLI), RecipeSideFields(COLESLAW)))
    tacos = replace(TACOS, ingredient_ids=frozenset({CABBAGE}))

    for seed in range(20):
        assert _sides(_with_sides([pork, tacos], seed=seed))[0] == RecipeSideFields(COLESLAW)


def test_a_side_picked_for_an_earlier_day_counts_as_needed():
    # The pork can only have coleslaw. Then the tacos prefer cabbage, which the coleslaw brings, over broccoli.
    pork = replace(PORK, sides=(RecipeSideFields(COLESLAW),))
    tacos = replace(TACOS, sides=(IngredientSideFields(BROCCOLI), IngredientSideFields(CABBAGE)))

    for seed in range(20):
        assert _sides(_with_sides([pork, tacos], seed=seed)) == [
            RecipeSideFields(COLESLAW),
            IngredientSideFields(CABBAGE),
        ]


def test_without_a_reusing_side_any_of_them_can_be_picked():
    pork = replace(PORK, sides=(IngredientSideFields(BROCCOLI), IngredientSideFields(RICE)))

    picked = {_sides(_with_sides([pork], seed=seed))[0] for seed in range(30)}

    assert picked == set(pork.sides)


def test_a_day_without_a_dinner_keeps_none():
    pork = replace(PORK, sides=(IngredientSideFields(BROCCOLI),))
    days = [PlanDayFields(day=date(2026, 12, 14), dinner=None)]

    assert pick_sides(days, [pork], side_recipes={}, random=Random(1)) == days


def test_the_same_seed_gives_the_same_sides():
    pork = replace(PORK, sides=(IngredientSideFields(BROCCOLI), IngredientSideFields(RICE), RecipeSideFields(COLESLAW)))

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
    stew = replace(_recipe(8, "Gryta"), sides=(rice, broccoli))
    fish = replace(_recipe(9, "Fisk"), sides=(rice, broccoli))
    days = [
        PlanDayFields(
            day=MONDAY, dinner=PlanDinnerFields(recipe_id=stew.id, recipe_name="Gryta", servings=4, side=broccoli)
        ),
        PlanDayFields(day=TUESDAY, dinner=PlanDinnerFields(recipe_id=fish.id, recipe_name="Fisk", servings=4)),
        PlanDayFields(day=WEDNESDAY, dinner=None, leftovers_servings=4),
    ]

    for seed in range(5):
        with_sides = pick_sides(days, [stew, fish], side_recipes={}, random=Random(seed), only=[TUESDAY, WEDNESDAY])
        assert with_sides[0] == days[0]
        assert with_sides[1].dinner.side == broccoli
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
    return broken_rules(recipe, day, _rules(**rules), nearby_of(day.day, planned))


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

    ranked = rank([BACON_PASTA, CRAYFISH, PORK_STEW, SOUP, TACOS], day, rules=rules, nearby=nearby_of(day.day, planned))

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
