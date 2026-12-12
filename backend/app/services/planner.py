"""The planner: proposes a dinner for each day of a period. Plain code with no I/O, so it is tested on its own."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from random import Random
from uuid import UUID

from app.repositories.protocols import PlanDayFields, PlanDinnerFields


@dataclass(frozen=True)
class Candidate:
    """A recipe the planner may propose."""

    id: UUID
    name: str


def days_of(first_day: date, last_day: date) -> list[date]:
    """Every day from first_day to last_day, both included."""
    return [first_day + timedelta(days=offset) for offset in range((last_day - first_day).days + 1)]


def propose(
    days: Sequence[date],
    candidates: Sequence[Candidate],
    *,
    last_planned: Mapping[UUID, date],
    recipe_gap_days: int,
    servings: int,
    random: Random,
) -> list[PlanDayFields]:
    """
    One dinner per day, in date order, picked at random among the candidates that pass the rules. A day where none
    passes gets no dinner.

    The recipe gap: a recipe planned on a day can come back `recipe_gap_days` days later at the earliest.
    `last_planned` is the latest earlier day each recipe was planned before the period, and the days proposed
    here count too. Candidates are picked in the order given, so a seeded `random` gives the same plan.
    """
    last = dict(last_planned)
    proposed: list[PlanDayFields] = []
    for day in days:
        passing = [
            recipe for recipe in candidates if recipe.id not in last or (day - last[recipe.id]).days >= recipe_gap_days
        ]
        if not passing:
            proposed.append(PlanDayFields(day=day, dinner=None))
            continue
        recipe = random.choice(passing)
        last[recipe.id] = day
        proposed.append(
            PlanDayFields(
                day=day, dinner=PlanDinnerFields(recipe_id=recipe.id, recipe_name=recipe.name, servings=servings)
            )
        )
    return proposed
