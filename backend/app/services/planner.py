"""The planner: proposes a dinner for each day of a period. Plain code with no I/O, so it is tested on its own."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from random import Random
from uuid import UUID

from app.repositories.protocols import (
    IngredientSideFields,
    LimitedTimeReason,
    PlanDayFields,
    PlanDinnerFields,
    PreferredSideFields,
    ProteinFamilyGapReason,
    ProteinGapReason,
    RecipeGapReason,
    RecipeSideFields,
    SlotReason,
    SpecialReason,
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
    # The ingredients on its lines, and its preferred sides in the order they are listed.
    ingredient_ids: frozenset[UUID] = frozenset()
    sides: tuple[PreferredSideFields, ...] = ()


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
class DayRules:
    """The rules of one day that don't come from the settings' gaps.

    `max_minutes` is the longest cooking time, or None for no limit. By default it is the weekday's limit
    (`weekday_rules`). A limited-time event replaces it, longer or shorter, with `limited_time` True, so an empty day
    names `limitedTime` rather than `weekdayTime`. `special_tag` makes the day special: its candidates are then the
    mains with that tag (case ignored) instead of the mains without any tag. Events (#60) fill these.
    """

    day: date
    max_minutes: int | None
    limited_time: bool = False
    special_tag: str | None = None


def weekday_rules(days: Sequence[date], rules: Rules) -> list[DayRules]:
    """Ordinary days with their weekday's cooking-time limit."""
    return [DayRules(day=day, max_minutes=rules.max_cooking_minutes[WEEKDAYS[day.weekday()]]) for day in days]


def _candidates_of(day: DayRules, candidates: Sequence[Candidate]) -> list[Candidate]:
    if day.special_tag is None:
        return [recipe for recipe in candidates if not recipe.special_tags]
    tag = day.special_tag.casefold()
    return [recipe for recipe in candidates if any(own.casefold() == tag for own in recipe.special_tags)]


@dataclass(frozen=True)
class _Broken:
    """The rules a candidate breaks on a day."""

    too_long: bool
    protein_gap: bool
    protein_family_gap: bool
    recipe_gap: bool

    @property
    def any(self) -> bool:
        return self.too_long or self.protein_gap or self.protein_family_gap or self.recipe_gap


def _broken(recipe: Candidate, day: DayRules, rules: Rules, history: History) -> _Broken:
    return _Broken(
        too_long=day.max_minutes is not None and recipe.cooking_minutes > day.max_minutes,
        # Recipes without a main protein have no family either, so they skip both protein gaps.
        protein_gap=_too_soon(history.proteins, recipe.protein_id, day.day, rules.protein_gap_days),
        protein_family_gap=_too_soon(history.families, recipe.family_id, day.day, rules.protein_family_gap_days),
        recipe_gap=_too_soon(history.recipes, recipe.id, day.day, rules.recipe_gap_days),
    )


def _reasons(day: DayRules, checked: Sequence[tuple[Candidate, _Broken]]) -> tuple[SlotReason, ...]:
    """Every rule that ruled out at least one candidate, in the API's order. Ids are sorted, so a plan repeats."""
    if day.special_tag is not None and not checked:
        return (SpecialReason(tag=day.special_tag),)
    reasons: list[SlotReason] = []
    if day.max_minutes is not None and any(broken.too_long for _, broken in checked):
        time = LimitedTimeReason if day.limited_time else WeekdayTimeReason
        reasons.append(time(max_minutes=day.max_minutes))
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
    days: Sequence[DayRules],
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

    The candidates on an ordinary day are the mains without a special tag, and on a special day the mains with its
    tag. `history` holds what was planned before the period; the days proposed here count too. Candidates are picked
    in the order given, so a seeded `random` gives the same plan.
    """
    history = History(dict(history.recipes), dict(history.proteins), dict(history.families))
    proposed: list[PlanDayFields] = []
    for day in days:
        checked = [(recipe, _broken(recipe, day, rules, history)) for recipe in _candidates_of(day, candidates)]
        passing = [recipe for recipe, broken in checked if not broken.any]
        if not passing:
            proposed.append(PlanDayFields(day=day.day, dinner=None, no_suitable_option=_reasons(day, checked)))
            continue
        recipe = random.choice(passing)
        history.add(day.day, recipe.id, recipe.protein_id, recipe.family_id)
        proposed.append(
            PlanDayFields(
                day=day.day, dinner=PlanDinnerFields(recipe_id=recipe.id, recipe_name=recipe.name, servings=servings)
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
