"""The planner on its own: one dinner per day, the recipe gap, and days nothing can fill."""

import uuid
from datetime import date
from random import Random

from app.services.planner import Candidate, days_of, propose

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
