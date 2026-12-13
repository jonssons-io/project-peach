"""The planner: proposes a dinner for each day of a period. Plain code with no I/O, so it is tested on its own."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from random import Random
from uuid import UUID

from app.repositories.protocols import (
    IngredientSideFields,
    PlanDayFields,
    PlanDinnerFields,
    PreferredSideFields,
    RecipeSideFields,
)


@dataclass(frozen=True)
class Candidate:
    """A recipe the planner may propose."""

    id: UUID
    name: str
    # The ingredients on its lines, and its preferred sides in the order they are listed.
    ingredient_ids: frozenset[UUID] = frozenset()
    sides: tuple[PreferredSideFields, ...] = ()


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


def side_ingredients(side: PreferredSideFields, side_recipes: Mapping[UUID, frozenset[UUID]]) -> frozenset[UUID]:
    """The ingredients a side brings: a plain ingredient itself, or a side recipe's lines' ingredients."""
    match side:
        case IngredientSideFields(ingredient_id=ingredient_id):
            return frozenset({ingredient_id})
        case RecipeSideFields(recipe_id=recipe_id):
            return side_recipes.get(recipe_id, frozenset())


def pick_sides(
    days: Sequence[PlanDayFields],
    candidates: Sequence[Candidate],
    *,
    side_recipes: Mapping[UUID, frozenset[UUID]],
    random: Random,
) -> list[PlanDayFields]:
    """
    One side for each dinner whose recipe has preferred sides, in date order; a dinner whose recipe has none gets
    none.

    A side that reuses an ingredient the plan already needs is preferred: one on a line of any of the period's
    dinners, or brought by a side picked for an earlier day. Among those, or among all the recipe's sides when none
    reuses one, the pick is random, in the order the recipe lists them, so a seeded `random` gives the same sides.
    `side_recipes` holds each side recipe's lines' ingredients.
    """
    by_id = {candidate.id: candidate for candidate in candidates}
    planned = [by_id.get(day.dinner.recipe_id) if day.dinner else None for day in days]
    needed: set[UUID] = set().union(*(recipe.ingredient_ids for recipe in planned if recipe is not None))
    with_sides: list[PlanDayFields] = []
    for day, recipe in zip(days, planned, strict=True):
        if day.dinner is None or recipe is None or not recipe.sides:
            with_sides.append(day)
            continue
        reusing = [side for side in recipe.sides if side_ingredients(side, side_recipes) & needed]
        side = random.choice(reusing or recipe.sides)
        needed |= side_ingredients(side, side_recipes)
        with_sides.append(replace(day, dinner=replace(day.dinner, side=side)))
    return with_sides
