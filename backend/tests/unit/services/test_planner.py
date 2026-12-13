"""The planner on its own: one dinner per day, the recipe gap, days nothing can fill, and each dinner's side."""

import uuid
from dataclasses import replace
from datetime import date, timedelta
from random import Random

from app.repositories.protocols import IngredientSideFields, PlanDayFields, PlanDinnerFields, RecipeSideFields
from app.services.planner import Candidate, days_of, pick_sides, propose

PORK = Candidate(id=uuid.UUID("00000000-0000-4000-8000-000000000001"), name="Fläskfilé")
TACOS = Candidate(id=uuid.UUID("00000000-0000-4000-8000-000000000002"), name="Tacos")
SOUP = Candidate(id=uuid.UUID("00000000-0000-4000-8000-000000000003"), name="Soppa")


def _plan(days, candidates, *, last_planned=None, gap=14, servings=4, seed=1):
    return propose(
        days,
        candidates,
        last_planned=last_planned or {},
        recipe_gap_days=gap,
        servings=servings,
        random=Random(seed),
    )


def _names(proposed):
    return [day.dinner.recipe_name if day.dinner else None for day in proposed]


def test_days_of_includes_both_ends():
    assert days_of(date(2026, 12, 30), date(2027, 1, 2)) == [
        date(2026, 12, 30),
        date(2026, 12, 31),
        date(2027, 1, 1),
        date(2027, 1, 2),
    ]
    assert days_of(date(2026, 12, 14), date(2026, 12, 14)) == [date(2026, 12, 14)]


def test_each_day_gets_a_dinner_at_the_servings_while_recipes_last():
    proposed = _plan(days_of(date(2026, 12, 14), date(2026, 12, 16)), [PORK, TACOS, SOUP], servings=6)

    assert [day.day for day in proposed] == days_of(date(2026, 12, 14), date(2026, 12, 16))
    assert sorted(_names(proposed)) == ["Fläskfilé", "Soppa", "Tacos"]
    assert {day.dinner.servings for day in proposed} == {6}
    assert {day.dinner.recipe_id for day in proposed} == {PORK.id, TACOS.id, SOUP.id}


def test_a_recipe_does_not_return_within_the_gap_and_days_without_a_passing_recipe_are_empty():
    proposed = _plan(days_of(date(2026, 12, 14), date(2026, 12, 18)), [PORK, TACOS], gap=3)

    names = _names(proposed)
    assert sorted(names[:2]) == ["Fläskfilé", "Tacos"]
    assert names[2] is None
    # Day 4 is three days after day 1, so day 1's recipe may come back; day 5 likewise for day 2's.
    assert names[3] == names[0]
    assert names[4] == names[1]


def test_the_gap_looks_back_before_the_period():
    # Pork was planned on 4 December: with a 14-day gap it may come back on 18 December at the earliest.
    proposed = _plan(days_of(date(2026, 12, 14), date(2026, 12, 18)), [PORK], last_planned={PORK.id: date(2026, 12, 4)})

    assert _names(proposed) == [None, None, None, None, "Fläskfilé"]


def test_a_gap_of_zero_allows_the_same_recipe_every_day():
    proposed = _plan(days_of(date(2026, 12, 14), date(2026, 12, 16)), [PORK], gap=0)

    assert _names(proposed) == ["Fläskfilé"] * 3


def test_no_recipes_gives_empty_days():
    proposed = _plan(days_of(date(2026, 12, 14), date(2026, 12, 15)), [])

    assert [day.dinner for day in proposed] == [None, None]


def test_the_same_seed_gives_the_same_plan():
    days = days_of(date(2026, 12, 14), date(2026, 12, 20))
    candidates = [PORK, TACOS, SOUP]

    assert _plan(days, candidates, gap=1, seed=7) == _plan(days, candidates, gap=1, seed=7)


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
