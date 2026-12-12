"""The planner: proposes a dinner for each day of a period. Plain code with no I/O, so it is tested on its own."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from random import Random
from uuid import UUID

from app.repositories.protocols import PlanDayFields, PlanDinnerFields, StoredEvent

COOK = "cook"
LEFTOVERS = "leftovers"
NONE = "none"


@dataclass(frozen=True)
class Candidate:
    """A recipe the planner may propose."""

    id: UUID
    name: str
    cooking_minutes: int = 1
    special_tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class DayRules:
    """What a day's events ask of it.

    `kind` is COOK for a day that cooks its own dinner, LEFTOVERS for a day that eats an earlier day's dinner, and NONE
    for a day with no dinner of its own to plan (no dinner, or ready-made meals from the freezer). `servings` is the
    day's own servings from a more-servings event, `special_tag` the tag of a special event and `max_minutes` the
    limit of a limited-time event.
    """

    kind: str = COOK
    servings: int | None = None
    special_tag: str | None = None
    max_minutes: int | None = None


ORDINARY_DAY = DayRules()


def day_rules(events: Iterable[StoredEvent]) -> dict[date, DayRules]:
    """Each day's rules from its events. A day without events is an ordinary day and isn't in the result."""
    by_day: dict[date, dict] = defaultdict(dict)
    for event in events:
        rules = by_day[event.day]
        match event.kind:
            case "noDinner":
                rules["kind"] = NONE
            case "needLeftovers":
                rules["kind"] = NONE if event.source_day is None else LEFTOVERS
            case "moreServings":
                rules["servings"] = event.servings
            case "special":
                rules["special_tag"] = event.tag
            case "limitedTime":
                rules["max_minutes"] = event.max_minutes
    return {day: DayRules(**rules) for day, rules in by_day.items()}


def same_tag(a: str, b: str) -> bool:
    """Special tags compare like names: case is ignored, accents count (the database's swedish_ci)."""
    return a.casefold() == b.casefold()


def fits(recipe: Candidate, rules: DayRules) -> bool:
    """Whether the recipe passes the day's own rules, before any gap: its special tag and its cooking-time limit.

    A recipe with a special tag fills only a special day with one of its tags, and a special day takes only those.
    """
    if rules.special_tag is None:
        if recipe.special_tags:
            return False
    elif not any(same_tag(tag, rules.special_tag) for tag in recipe.special_tags):
        return False
    return rules.max_minutes is None or recipe.cooking_minutes <= rules.max_minutes


def days_of(first_day: date, last_day: date) -> list[date]:
    """Every day from first_day to last_day, both included."""
    return [first_day + timedelta(days=offset) for offset in range((last_day - first_day).days + 1)]


@dataclass
class _Gaps:
    """The days each recipe is planned on, to keep the recipe gap in both directions."""

    gap_days: int
    planned: dict[UUID, list[date]] = field(default_factory=lambda: defaultdict(list))

    def add(self, recipe_id: UUID, day: date) -> None:
        self.planned[recipe_id].append(day)

    def allows(self, recipe_id: UUID, day: date) -> bool:
        return all(abs((day - other).days) >= self.gap_days for other in self.planned.get(recipe_id, ()))


def propose(
    days: Sequence[date],
    candidates: Sequence[Candidate],
    *,
    last_planned: Mapping[UUID, date],
    recipe_gap_days: int,
    servings: int,
    random: Random,
    rules: Mapping[date, DayRules] | None = None,
    kept: Sequence[PlanDayFields] = (),
) -> list[PlanDayFields]:
    """
    A proposal for each of `days`, in date order.

    A cooking day gets a dinner picked at random among the candidates that pass its rules (`fits`) and the recipe gap,
    or no dinner when none passes. A leftovers day gets no dinner of its own and keeps its servings for the day it eats
    from, and a day with nothing to plan gets nothing. A day's servings are its more-servings event's, or `servings`.

    The recipe gap: a recipe planned on a day can come back `recipe_gap_days` days later at the earliest, in both
    directions. `last_planned` is the latest earlier day each recipe was planned before the plan, `kept` are the plan's
    days that keep their dinner, and the days proposed here count too. Candidates are picked in the order given, so a
    seeded `random` gives the same plan.
    """
    rules = rules or {}
    gaps = _Gaps(recipe_gap_days)
    for recipe_id, day in last_planned.items():
        gaps.add(recipe_id, day)
    for kept_day in kept:
        if kept_day.dinner is not None and kept_day.dinner.recipe_id is not None:
            gaps.add(kept_day.dinner.recipe_id, kept_day.day)

    proposed: list[PlanDayFields] = []
    for day in sorted(days):
        day_rule = rules.get(day, ORDINARY_DAY)
        own_servings = day_rule.servings or servings
        if day_rule.kind == NONE:
            proposed.append(PlanDayFields(day=day, dinner=None))
            continue
        if day_rule.kind == LEFTOVERS:
            proposed.append(PlanDayFields(day=day, dinner=None, leftovers_servings=own_servings))
            continue
        passing = [recipe for recipe in candidates if fits(recipe, day_rule) and gaps.allows(recipe.id, day)]
        if not passing:
            proposed.append(PlanDayFields(day=day, dinner=None))
            continue
        recipe = random.choice(passing)
        gaps.add(recipe.id, day)
        proposed.append(
            PlanDayFields(
                day=day, dinner=PlanDinnerFields(recipe_id=recipe.id, recipe_name=recipe.name, servings=own_servings)
            )
        )
    return proposed
