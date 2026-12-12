"""The planner on its own: one dinner per day, the recipe gap, days nothing can fill, and the days' events."""

import uuid
from datetime import date
from random import Random

from app.repositories.protocols import PlanDayFields, PlanDinnerFields, StoredEvent
from app.services.planner import COOK, LEFTOVERS, NONE, Candidate, DayRules, day_rules, days_of, fits, propose

PORK = Candidate(id=uuid.UUID("00000000-0000-4000-8000-000000000001"), name="Fläskfilé")
TACOS = Candidate(id=uuid.UUID("00000000-0000-4000-8000-000000000002"), name="Tacos")
SOUP = Candidate(id=uuid.UUID("00000000-0000-4000-8000-000000000003"), name="Soppa")


def _plan(days, candidates, *, last_planned=None, gap=14, servings=4, seed=1, rules=None, kept=()):
    return propose(
        days,
        candidates,
        last_planned=last_planned or {},
        recipe_gap_days=gap,
        servings=servings,
        random=Random(seed),
        rules=rules,
        kept=kept,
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


QUICK = Candidate(id=uuid.UUID("00000000-0000-4000-8000-000000000004"), name="Snabbpasta", cooking_minutes=15)
CRAYFISH = Candidate(
    id=uuid.UUID("00000000-0000-4000-8000-000000000005"), name="Kräftor", special_tags=("Kräftskiva", "Fest")
)
STEW = Candidate(id=uuid.UUID("00000000-0000-4000-8000-000000000006"), name="Gryta", cooking_minutes=120)
MON, TUE, WED, THU = (date(2026, 12, 14 + offset) for offset in range(4))


def _event(day, kind, **fields):
    return StoredEvent(id=uuid.uuid4(), day=day, kind=kind, note=None, **fields)


def test_day_rules_come_from_the_days_events():
    rules = day_rules(
        [
            _event(MON, "moreServings", servings=8),
            _event(MON, "limitedTime", max_minutes=20),
            _event(MON, "special", tag="Fest"),
            _event(TUE, "noDinner"),
            _event(WED, "needLeftovers", source_day=MON),
            _event(WED, "moreServings", servings=2),
            _event(THU, "needLeftovers"),
        ]
    )

    assert rules == {
        MON: DayRules(kind=COOK, servings=8, special_tag="Fest", max_minutes=20),
        TUE: DayRules(kind=NONE),
        WED: DayRules(kind=LEFTOVERS, servings=2),
        THU: DayRules(kind=NONE),
    }


def test_special_recipes_fill_only_their_special_days_and_tags_ignore_case():
    assert fits(PORK, DayRules())
    assert not fits(CRAYFISH, DayRules())
    assert fits(CRAYFISH, DayRules(special_tag="kräftskiva"))
    assert not fits(PORK, DayRules(special_tag="Kräftskiva"))
    assert not fits(CRAYFISH, DayRules(special_tag="Kraftskiva"))


def test_a_limited_time_day_takes_only_recipes_within_its_minutes():
    assert fits(QUICK, DayRules(max_minutes=15))
    assert not fits(STEW, DayRules(max_minutes=15))
    assert fits(STEW, DayRules(max_minutes=600))


def test_each_day_follows_its_rules():
    rules = {
        MON: DayRules(servings=8, max_minutes=20),
        TUE: DayRules(kind=NONE),
        WED: DayRules(kind=LEFTOVERS, servings=2),
        THU: DayRules(special_tag="Fest"),
    }

    proposed = _plan([MON, TUE, WED, THU], [STEW, QUICK, CRAYFISH], rules=rules)

    assert proposed == [
        PlanDayFields(day=MON, dinner=PlanDinnerFields(recipe_id=QUICK.id, recipe_name="Snabbpasta", servings=8)),
        PlanDayFields(day=TUE, dinner=None),
        PlanDayFields(day=WED, dinner=None, leftovers_servings=2),
        PlanDayFields(day=THU, dinner=PlanDinnerFields(recipe_id=CRAYFISH.id, recipe_name="Kräftor", servings=4)),
    ]


def test_a_leftovers_day_without_more_servings_keeps_the_default_servings():
    assert _plan([WED], [PORK], rules={WED: DayRules(kind=LEFTOVERS)}, servings=5) == [
        PlanDayFields(day=WED, dinner=None, leftovers_servings=5)
    ]


def test_a_day_proposed_again_keeps_the_gap_to_kept_days_on_both_sides():
    # Tuesday is proposed again between a kept Monday (pork) and a kept Thursday (tacos), with a 3-day gap.
    kept = [
        PlanDayFields(day=MON, dinner=PlanDinnerFields(recipe_id=PORK.id, recipe_name="Fläskfilé", servings=4)),
        PlanDayFields(day=THU, dinner=PlanDinnerFields(recipe_id=TACOS.id, recipe_name="Tacos", servings=4)),
        PlanDayFields(day=WED, dinner=None, leftovers_servings=4),
    ]

    assert _names(_plan([TUE], [PORK, TACOS, SOUP], gap=3, kept=kept)) == ["Soppa"]
    assert _names(_plan([TUE], [PORK, TACOS], gap=3, kept=kept)) == [None]
