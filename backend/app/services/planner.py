"""The planner: proposes a dinner for each day of a period. Plain code with no I/O, so it is tested on its own."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from random import Random
from uuid import UUID

from app.repositories.protocols import (
    PlanDayFields,
    PlanDinnerFields,
    ProteinFamilyGapReason,
    ProteinGapReason,
    RecipeGapReason,
    SlotReason,
    WeekdayTimeReason,
)
from app.weekdays import WEEKDAYS


@dataclass(frozen=True)
class Candidate:
    """A main recipe the planner may propose, with its main protein and that protein's family (None without one)."""

    id: UUID
    name: str
    cooking_minutes: int
    special_tags: tuple[str, ...] = ()
    protein_id: UUID | None = None
    family_id: UUID | None = None


@dataclass(frozen=True)
class Rules:
    """The household's rules that can leave a day empty, from its settings.

    `max_cooking_minutes` has a limit, or None for none, for each weekday in app.weekdays. A gap of N days lets the
    recipe, protein or family come back N days later at the earliest; 0 rules nothing out.
    """

    max_cooking_minutes: Mapping[str, int | None]
    protein_gap_days: int
    protein_family_gap_days: int
    recipe_gap_days: int

    @property
    def longest_gap(self) -> int:
        return max(self.protein_gap_days, self.protein_family_gap_days, self.recipe_gap_days)


@dataclass
class History:
    """The latest earlier day each recipe, main protein and protein family was planned."""

    recipes: dict[UUID, date] = field(default_factory=dict)
    proteins: dict[UUID, date] = field(default_factory=dict)
    families: dict[UUID, date] = field(default_factory=dict)

    def add(self, day: date, recipe_id: UUID, protein_id: UUID | None, family_id: UUID | None) -> None:
        _keep_latest(self.recipes, recipe_id, day)
        if protein_id is not None:
            _keep_latest(self.proteins, protein_id, day)
        if family_id is not None:
            _keep_latest(self.families, family_id, day)


def _keep_latest(latest: dict[UUID, date], key: UUID, day: date) -> None:
    if key not in latest or latest[key] < day:
        latest[key] = day


def days_of(first_day: date, last_day: date) -> list[date]:
    """Every day from first_day to last_day, both included."""
    return [first_day + timedelta(days=offset) for offset in range((last_day - first_day).days + 1)]


def _too_soon(latest: Mapping[UUID, date], key: UUID | None, day: date, gap_days: int) -> bool:
    return key is not None and key in latest and (day - latest[key]).days < gap_days


@dataclass(frozen=True)
class _Broken:
    """The rules a candidate breaks on a day."""

    weekday_time: bool
    protein_gap: bool
    protein_family_gap: bool
    recipe_gap: bool

    @property
    def any(self) -> bool:
        return self.weekday_time or self.protein_gap or self.protein_family_gap or self.recipe_gap


def _broken(recipe: Candidate, day: date, max_minutes: int | None, rules: Rules, history: History) -> _Broken:
    return _Broken(
        weekday_time=max_minutes is not None and recipe.cooking_minutes > max_minutes,
        # Recipes without a main protein have no family either, so they skip both protein gaps.
        protein_gap=_too_soon(history.proteins, recipe.protein_id, day, rules.protein_gap_days),
        protein_family_gap=_too_soon(history.families, recipe.family_id, day, rules.protein_family_gap_days),
        recipe_gap=_too_soon(history.recipes, recipe.id, day, rules.recipe_gap_days),
    )


def _reasons(checked: Sequence[tuple[Candidate, _Broken]], max_minutes: int | None) -> tuple[SlotReason, ...]:
    """Every rule that ruled out at least one candidate, in the API's order. Ids are sorted, so a plan repeats."""
    reasons: list[SlotReason] = []
    if max_minutes is not None and any(broken.weekday_time for _, broken in checked):
        reasons.append(WeekdayTimeReason(max_minutes=max_minutes))
    proteins = {recipe.protein_id for recipe, broken in checked if broken.protein_gap and recipe.protein_id}
    if proteins:
        reasons.append(ProteinGapReason(ingredient_ids=tuple(sorted(proteins, key=str))))
    families = {recipe.family_id for recipe, broken in checked if broken.protein_family_gap and recipe.family_id}
    if families:
        reasons.append(ProteinFamilyGapReason(protein_family_ids=tuple(sorted(families, key=str))))
    if any(broken.recipe_gap for _, broken in checked):
        reasons.append(RecipeGapReason())
    return tuple(reasons)


def propose(
    days: Sequence[date],
    candidates: Sequence[Candidate],
    *,
    rules: Rules,
    history: History,
    servings: int,
    random: Random,
) -> list[PlanDayFields]:
    """
    One dinner per day, in date order, picked at random among the day's candidates that pass every rule. A day where
    none passes gets no dinner, flagged No suitable option with the rules that ruled them out.

    The candidates on an ordinary day are the mains without a special tag. `history` holds what was planned before
    the period; the days proposed here count too. Candidates are picked in the order given, so a seeded `random`
    gives the same plan.
    """
    history = History(dict(history.recipes), dict(history.proteins), dict(history.families))
    ordinary = [recipe for recipe in candidates if not recipe.special_tags]
    proposed: list[PlanDayFields] = []
    for day in days:
        max_minutes = rules.max_cooking_minutes[WEEKDAYS[day.weekday()]]
        checked = [(recipe, _broken(recipe, day, max_minutes, rules, history)) for recipe in ordinary]
        passing = [recipe for recipe, broken in checked if not broken.any]
        if not passing:
            proposed.append(PlanDayFields(day=day, dinner=None, no_suitable_option=_reasons(checked, max_minutes)))
            continue
        recipe = random.choice(passing)
        history.add(day, recipe.id, recipe.protein_id, recipe.family_id)
        proposed.append(
            PlanDayFields(
                day=day, dinner=PlanDinnerFields(recipe_id=recipe.id, recipe_name=recipe.name, servings=servings)
            )
        )
    return proposed
