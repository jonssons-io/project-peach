"""The planner: proposes a dinner for each day of a period. Plain code with no I/O, so it is tested on its own."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from random import Random
from types import MappingProxyType
from uuid import UUID

from app.repositories.protocols import (
    DaySide,
    IngredientSideFields,
    LimitedTimeReason,
    MainSide,
    NoCookingReason,
    PlanDayFields,
    PlanDinnerFields,
    PreferredSideFields,
    ProteinFamilyGapReason,
    ProteinGapReason,
    RecipeGapReason,
    RecipeSideFields,
    SlotReason,
    SpecialReason,
    StoredEvent,
    StoredRecipe,
    WeekdayTimeReason,
)
from app.services.extras import DAY, FREEZER, FRIDGE_DAYS, NO_EXTRA, Extra, Settled, settle
from app.services.leftovers import Eating
from app.services.packs import COVERAGE_RANK, RunningStock
from app.services.ready_meals import ReadyStock
from app.weekdays import WEEKDAYS

# What a day does (DayRules.kind): it cooks its own dinner, eats an earlier day's leftovers, or has nothing to plan.
COOK = "cook"
LEFTOVERS = "leftovers"
NONE = "none"


@dataclass(frozen=True)
class Candidate:
    """A main recipe the planner may propose, with its main protein and that protein's family (None without one)."""

    id: UUID
    name: str
    cooking_minutes: int
    special_tags: tuple[str, ...] = ()
    protein_id: UUID | None = None
    family_id: UUID | None = None
    # The ingredients on its lines, and its sides in the order they are listed.
    ingredient_ids: frozenset[UUID] = frozenset()
    sides: tuple[MainSide, ...] = ()
    # Its tags: it can be cooked bigger for a leftovers day, and a box of it can go in the freezer (#70).
    leftover_friendly: bool = False
    freezable: bool = False
    # One of the household's favourites, which have a recipe gap of their own (#328).
    favourite: bool = False
    # Whether any of its lines is a fresh (perishable) ingredient; the recipe's own lines, not its sides'.
    has_fresh: bool = False


@dataclass(frozen=True)
class Rules:
    """The household's rules that can leave a day empty, from its settings.

    `max_cooking_minutes` has a limit, or None for none, for each weekday in app.weekdays. A gap of N days lets the
    recipe, protein or family come back N days later at the earliest; 0 rules nothing out. A favourite recipe has
    `favourite_recipe_gap_days` instead of `recipe_gap_days`.
    """

    max_cooking_minutes: Mapping[str, int | None]
    protein_gap_days: int
    protein_family_gap_days: int
    recipe_gap_days: int
    favourite_recipe_gap_days: int
    # Cook leftover-friendly recipes double (`alwaysMakeLeftovers`).
    always_make_leftovers: bool = False

    @property
    def longest_gap(self) -> int:
        """How far from a day another dinner can matter to it."""
        return max(
            self.protein_gap_days, self.protein_family_gap_days, self.recipe_gap_days, self.favourite_recipe_gap_days
        )

    def recipe_gap_of(self, recipe: Candidate) -> int:
        return self.favourite_recipe_gap_days if recipe.favourite else self.recipe_gap_days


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


@dataclass(frozen=True)
class Shopping:
    """The shopping days of one plan, for the fresh-first ranking.

    `big_day` is the big shop before the plan starts, and the weekly shop (`weekly_weekday`, 0 = Monday) comes every
    week after it, the way the shopping lists are built: the first one is the first such weekday after `big_day`.
    """

    big_day: date
    weekly_weekday: int

    @classmethod
    def of_plan(cls, first_day: date, today: date, *, big_weekday: int, weekly_weekday: int) -> Shopping:
        """The big shop is on the last `big_weekday` on or before the plan's first day, but not before today when the
        plan hasn't started."""
        big_day = first_day - timedelta(days=(first_day.weekday() - big_weekday) % 7)
        if first_day >= today:
            big_day = max(big_day, today)
        return cls(big_day=big_day, weekly_weekday=weekly_weekday)

    def days_since(self, day: date) -> int | None:
        """Days from the latest shopping day on or before `day` (0 on the shopping day itself), or None for a day
        before the big shop."""
        if day < self.big_day:
            return None
        weekly = day - timedelta(days=(day.weekday() - self.weekly_weekday) % 7)
        latest = weekly if weekly > self.big_day else self.big_day
        return (day - latest).days


@dataclass(frozen=True)
class Freshness:
    """The windows of the fresh-first ranking, in days since the latest shopping day (`Shopping.days_since`).

    On a day up to `early_max_days` after shopping, recipes with a fresh ingredient rank first. From `late_min_days`
    on, recipes without one rank first. In between there is no preference. Perishables are taken to keep from one
    weekly shop to the next, so by default every day is early.
    """

    early_max_days: int = 7
    late_min_days: int = 8

    def __post_init__(self) -> None:
        if self.early_max_days < 0 or self.late_min_days <= self.early_max_days:
            raise ValueError("late_min_days must be greater than early_max_days, which is at least 0.")

    def tier(self, recipe: Candidate, day: date, shopping: Shopping | None) -> int:
        """0 for a recipe the day prefers, 1 for one it doesn't; 0 for all when the day has no preference."""
        since = None if shopping is None else shopping.days_since(day)
        if since is None:
            return 0
        if since <= self.early_max_days:
            return 0 if recipe.has_fresh else 1
        if since >= self.late_min_days:
            return 1 if recipe.has_fresh else 0
        return 0


def days_of(first_day: date, last_day: date) -> list[date]:
    """Every day from first_day to last_day, both included."""
    return [first_day + timedelta(days=offset) for offset in range((last_day - first_day).days + 1)]


@dataclass(frozen=True)
class Planned:
    """A day that keeps its dinner while other days of its plan are proposed again, with the recipe's main protein and
    family as they are now."""

    day: date
    recipe_id: UUID
    protein_id: UUID | None = None
    family_id: UUID | None = None


@dataclass
class _Nearby:
    """Every day each recipe, main protein and protein family is planned on, before and after, for the gaps."""

    recipes: dict[UUID, list[date]] = field(default_factory=lambda: defaultdict(list))
    proteins: dict[UUID, list[date]] = field(default_factory=lambda: defaultdict(list))
    families: dict[UUID, list[date]] = field(default_factory=lambda: defaultdict(list))

    def add(self, day: date, recipe_id: UUID, protein_id: UUID | None, family_id: UUID | None) -> None:
        self.recipes[recipe_id].append(day)
        if protein_id is not None:
            self.proteins[protein_id].append(day)
        if family_id is not None:
            self.families[family_id].append(day)


def nearby_of(day: date, planned: Iterable[Planned]) -> _Nearby:
    """The planned days around `day`, for checking one day: `day` itself is left out, so a day is checked as if it
    were empty."""
    nearby = _Nearby()
    for other in planned:
        if other.day != day:
            nearby.add(other.day, other.recipe_id, other.protein_id, other.family_id)
    return nearby


def _too_close(planned: Mapping[UUID, Sequence[date]], key: UUID | None, day: date, gap_days: int) -> bool:
    """Whether `key` is planned less than the gap away from `day`, on either side."""
    return key is not None and any(abs((day - other).days) < gap_days for other in planned.get(key, ()))


@dataclass(frozen=True)
class DayRules:
    """The rules of one day that don't come from the settings' gaps.

    `max_minutes` is the longest cooking time, or None for no limit. By default it is the weekday's limit
    (`weekday_rules`). A limited-time event replaces it, longer or shorter, with `limited_time` True, so an empty day
    names `limitedTime` rather than `weekdayTime`. `special_tag` makes the day special: its candidates are then the
    mains with that tag (case ignored) instead of the mains without any tag. The day's events fill these
    (`event_rules`).

    `kind` is COOK for a day that cooks its own dinner, LEFTOVERS for a day that eats an earlier day's dinner, and NONE
    for a day with nothing to plan: no dinner, or ready-made meals from the freezer. `servings` is the day's own
    servings from a more-servings event, or None for the household's default.
    """

    day: date
    max_minutes: int | None
    limited_time: bool = False
    special_tag: str | None = None
    kind: str = COOK
    servings: int | None = None
    # Any event on the day: such a day can't be a leftovers day the planner makes (#70).
    has_event: bool = False
    # For a day that eats an event's leftovers from an earlier day, that day.
    leftovers_from: date | None = None
    # A noCooking event's day (#343): nothing that needs cooking is made. It has no `max_minutes`.
    no_cooking: bool = False

    @property
    def side_minutes(self) -> int | None:
        """The longest a side recipe made that day may take: 0 on a day without cooking."""
        return 0 if self.no_cooking else self.max_minutes

    @property
    def wants_food(self) -> bool:
        """A day without cooking that the planner has to find something for: no event says what it eats."""
        return self.no_cooking and self.kind == COOK


def weekday_rules(days: Sequence[date], rules: Rules) -> list[DayRules]:
    """Ordinary days with their weekday's cooking-time limit."""
    return [DayRules(day=day, max_minutes=rules.max_cooking_minutes[WEEKDAYS[day.weekday()]]) for day in days]


def event_rules(days: Sequence[date], rules: Rules, events: Iterable[StoredEvent]) -> list[DayRules]:
    """Each day's rules: its weekday's cooking-time limit, changed by the day's events."""
    by_day = {day.day: day for day in weekday_rules(days, rules)}
    for event in events:
        day = by_day.get(event.day)
        if day is None:
            continue
        day = replace(day, has_event=True)
        match event.kind:
            case "noDinner":
                day = replace(day, kind=NONE)
            case "needLeftovers":
                day = replace(
                    day,
                    kind=NONE if event.source_day is None else LEFTOVERS,
                    leftovers_from=event.source_day,
                )
            case "moreServings":
                day = replace(day, servings=event.servings)
            case "special":
                day = replace(day, special_tag=event.tag)
            case "limitedTime":
                day = replace(day, max_minutes=event.max_minutes, limited_time=True)
            case "noCooking":
                day = replace(day, max_minutes=None, no_cooking=True)
        by_day[event.day] = day
    return [by_day[day] for day in days]


def _is_candidate(recipe: Candidate, day: DayRules) -> bool:
    """A special day's candidates have its tag (case ignored), and an ordinary day's have no special tag."""
    if day.special_tag is None:
        return not recipe.special_tags
    tag = day.special_tag.casefold()
    return any(own.casefold() == tag for own in recipe.special_tags)


def _candidates_of(day: DayRules, candidates: Sequence[Candidate]) -> list[Candidate]:
    return [recipe for recipe in candidates if _is_candidate(recipe, day)]


@dataclass(frozen=True)
class SideRecipes:
    """What the planner needs to know about the side recipes: how long each takes, on a cooking day (#361) as on a day
    that makes sides without cooking a main (#340), and which are leftover friendly."""

    minutes: Mapping[UUID, int] = field(default_factory=dict)
    leftover_friendly: frozenset[UUID] = frozenset()

    @classmethod
    def of(cls, recipes: Iterable[StoredRecipe]) -> SideRecipes:
        sides = [recipe for recipe in recipes if recipe.is_side]
        return cls(
            minutes={recipe.id: recipe.cooking_minutes for recipe in sides},
            leftover_friendly=frozenset(recipe.id for recipe in sides if recipe.leftover_friendly),
        )

    def is_friendly(self, side: PreferredSideFields) -> bool:
        """Whether the side starts as leftovers on a leftovers day: never a plain ingredient."""
        return isinstance(side, RecipeSideFields) and side.recipe_id in self.leftover_friendly

    def within(self, side: PreferredSideFields, max_minutes: int | None) -> bool:
        """Whether a day with this limit has time to make the side. A plain ingredient takes no time."""
        if max_minutes is None or isinstance(side, IngredientSideFields):
            return True
        return self.minutes.get(side.recipe_id, 0) <= max_minutes

    def needs_cooking(self, side: PreferredSideFields) -> bool:
        """Whether a day that makes the side itself has to cook it: a side recipe with a cooking time above 0. The one
        definition of it, for the days without cooking (#343) and for what the plan answers (#413)."""
        return not self.within(side, 0)

    def slowest(self, sides: Iterable[PreferredSideFields]) -> tuple[UUID, int] | None:
        """The side recipe among these that takes longest, and its minutes: the first when several take as long. None
        when there is no side recipe."""
        times = [
            (side.recipe_id, self.minutes[side.recipe_id])
            for side in sides
            if isinstance(side, RecipeSideFields) and side.recipe_id in self.minutes
        ]
        return max(times, key=lambda time: time[1], default=None)

    def brought(self, recipe: Candidate, max_minutes: int | None) -> list[PreferredSideFields]:
        """The sides that count for the time of a recipe whose sides aren't picked yet (#361): the always served ones,
        and the quickest of the varied when none of them fits. When one fits, the day gets that one."""
        always = [side.side for side in recipe.sides if side.always]
        varied = _varied(recipe)
        if not varied or any(self.within(side, max_minutes) for side in varied):
            return always
        return [*always, self.fitting(varied, max_minutes)[0]]

    def fitting(self, varied: Sequence[PreferredSideFields], max_minutes: int | None) -> list[PreferredSideFields]:
        """The varied sides a cooking day may get (#361): those that fit its limit, or the quickest when none does."""
        if fits := [side for side in varied if self.within(side, max_minutes)]:
            return fits
        # A plain ingredient always fits, so these are all side recipes.
        quickest = min((self.minutes[side.recipe_id] for side in varied), default=0)
        return [side for side in varied if self.minutes[side.recipe_id] == quickest]

    def fit_leftovers(self, recipe: Candidate, max_minutes: int | None) -> bool:
        """Whether a day with this limit can eat the recipe's leftovers: every always served side it would make fits,
        and so does one of the varied sides when it may have to make one."""
        always = [side.side for side in recipe.sides if side.always and not self.is_friendly(side.side)]
        varied = [side.side for side in recipe.sides if not side.always]
        return all(self.within(side, max_minutes) for side in always) and (
            all(map(self.is_friendly, varied)) or any(self.within(side, max_minutes) for side in varied)
        )

    def without_cooking(self, recipe: Candidate, made: Iterable[PreferredSideFields]) -> bool:
        """Whether a day without cooking (#343) can make these sides of the recipe. None may need cooking, except a
        varied one when the recipe has another that doesn't, which the day then gets instead (`pick_varied`)."""
        varied = _varied(recipe)
        # One that was taken off the recipe is gone from the day too.
        on_recipe = {side.side for side in recipe.sides}
        cooked = [side for side in made if side in on_recipe and self.needs_cooking(side)]
        return all(side in varied for side in cooked) and (not cooked or not all(map(self.needs_cooking, varied)))

    def fit_without_cooking(
        self,
        recipe: Candidate,
        *,
        cooked: Collection[PreferredSideFields] | None = None,
        had: PlanDayFields | None = None,
    ) -> bool:
        """Whether a day without cooking can eat the recipe's leftovers. `cooked` is the sides its cooking day has, None
        while they aren't picked. `had` is the day as it was: the sides it has for this recipe are what counts, so one
        the household set to be leftovers, or removed, rules nothing out."""
        if had is not None and had.leftovers_servings is not None and had.sides_recipe_id == recipe.id:
            made = [side.side for side in had.sides if not side.leftovers]
        else:
            made = [
                side.side
                for side in recipe.sides
                if (cooked is None or side.side in cooked) and not self.is_friendly(side.side)
            ]
        return self.without_cooking(recipe, made)


def _varied(recipe: Candidate) -> list[PreferredSideFields]:
    return [side.side for side in recipe.sides if not side.always]


def can_arrive(
    recipe: Candidate, sides: Iterable[PreferredSideFields], side_recipes: SideRecipes, *, no_cooking: bool
) -> bool:
    """Whether a day can make the recipe with these sides of it: on a day without cooking (#343) neither the main nor
    its sides may need cooking. Every other rule only ranks a recipe for the household, and doesn't count here."""
    return not no_cooking or (recipe.cooking_minutes == 0 and side_recipes.without_cooking(recipe, sides))


def can_have(recipe: Candidate, day: DayRules, side_recipes: SideRecipes) -> bool:
    """`can_arrive` with all the sides the recipe has, for a dinner whose sides aren't picked yet."""
    return can_arrive(recipe, [side.side for side in recipe.sides], side_recipes, no_cooking=day.no_cooking)


def ready_recipes(
    day: DayRules, mains: Sequence[Candidate], side_recipes: SideRecipes, had: PlanDayFields | None = None
) -> set[UUID]:
    """The recipes whose ready-made meals a day may get when no recipe passes (#239): the mains it could cook, apart
    from the rules that cooking brings (time and gaps), so a special day takes only its tag's. A side that takes too
    long doesn't rule its main out: the day goes without it (`eating_sides`). On a day without cooking (#343) a side
    that needs cooking does: it is never left out there. `had` is the day as it was, whose sides count when it already
    ate this recipe's meals."""

    def made(recipe: Candidate) -> list[PreferredSideFields]:
        if had is not None and had.leftovers_servings is None and had.sides_recipe_id == recipe.id:
            return [side.side for side in had.sides]
        return [side.side for side in recipe.sides]

    return {
        recipe.id
        for recipe in _candidates_of(day, mains)
        if not day.no_cooking or side_recipes.without_cooking(recipe, made(recipe))
    }


@dataclass(frozen=True)
class Feeder:
    """A cooking day that keeps its dinner while other days are proposed, and could be cooked bigger for a day without
    cooking (#343): its recipe is leftover friendly, and no other day eats from it."""

    day: date
    recipe: Candidate
    sides: tuple[PreferredSideFields, ...]


@dataclass(frozen=True)
class _Broken:
    """The rules a candidate breaks on a day."""

    time: LimitedTimeReason | WeekdayTimeReason | SideTimeReason | None
    protein_gap: bool
    protein_family_gap: bool
    recipe_gap: bool

    @property
    def any(self) -> bool:
        return self.time is not None or self.protein_gap or self.protein_family_gap or self.recipe_gap


def _broken(
    recipe: Candidate,
    day: DayRules,
    rules: Rules,
    nearby: _Nearby,
    side_recipes: SideRecipes,
    made: Iterable[PreferredSideFields] | None = None,
) -> _Broken:
    """`made` is the sides the day has, or None while they aren't picked (`SideRecipes.brought`)."""
    sides = side_recipes.brought(recipe, day.max_minutes) if made is None else made
    return _Broken(
        time=_time_broken(day, recipe.cooking_minutes, sides, side_recipes),
        # Recipes without a main protein have no family either, so they skip both protein gaps.
        protein_gap=_too_close(nearby.proteins, recipe.protein_id, day.day, rules.protein_gap_days),
        protein_family_gap=_too_close(nearby.families, recipe.family_id, day.day, rules.protein_family_gap_days),
        recipe_gap=_too_close(nearby.recipes, recipe.id, day.day, rules.recipe_gap_of(recipe)),
    )


def _reasons(day: DayRules, checked: Sequence[tuple[Candidate, _Broken]]) -> tuple[SlotReason, ...]:
    """Every rule that ruled out at least one candidate, in the API's order. Ids are sorted, so a plan repeats."""
    if day.special_tag is not None and not checked:
        return (SpecialReason(tag=day.special_tag),)
    reasons: list[SlotReason] = [NoCookingReason()] if day.no_cooking else []
    if day.max_minutes is not None and any(broken.time is not None for _, broken in checked):
        reasons.append(_time_reason(day, day.max_minutes))
    proteins = {recipe.protein_id for recipe, broken in checked if broken.protein_gap and recipe.protein_id}
    if proteins:
        reasons.append(ProteinGapReason(ingredient_ids=tuple(sorted(proteins, key=str))))
    families = {recipe.family_id for recipe, broken in checked if broken.protein_family_gap and recipe.family_id}
    if families:
        reasons.append(ProteinFamilyGapReason(protein_family_ids=tuple(sorted(families, key=str))))
    if any(broken.recipe_gap for _, broken in checked):
        reasons.append(RecipeGapReason())
    return tuple(reasons)


@dataclass(frozen=True)
class MissingTagReason:
    """The day is special, and the recipe doesn't have its tag."""

    tag: str


@dataclass(frozen=True)
class SpecialRecipeReason:
    """The day is ordinary, and the recipe has these special tags."""

    tags: tuple[str, ...]


@dataclass(frozen=True)
class SideTimeReason:
    """A side recipe that a day makes takes longer than the day's limit (`time`), and longer than the day's main."""

    time: LimitedTimeReason | WeekdayTimeReason
    recipe_id: UUID
    cooking_minutes: int


# A rule one recipe would break on a day, the API's CandidateRule.
CandidateReason = (
    LimitedTimeReason
    | WeekdayTimeReason
    | NoCookingReason
    | MissingTagReason
    | SpecialRecipeReason
    | ProteinGapReason
    | ProteinFamilyGapReason
    | RecipeGapReason
    | SideTimeReason
)


def _time_reason(day: DayRules, max_minutes: int) -> LimitedTimeReason | WeekdayTimeReason:
    return (LimitedTimeReason if day.limited_time else WeekdayTimeReason)(max_minutes=max_minutes)


def _time_broken(
    day: DayRules, main_minutes: int, sides: Iterable[PreferredSideFields], side_recipes: SideRecipes
) -> LimitedTimeReason | WeekdayTimeReason | SideTimeReason | None:
    """The time rule, when the longest of what a day makes is over its limit: its main, at `main_minutes` (0 on a day
    that cooks none), or one of these sides. They are cooked at the same time, so their times are never added. It is
    about the main unless a side takes longer than it."""
    slowest = side_recipes.slowest(sides)
    longest = max(main_minutes, 0 if slowest is None else slowest[1])
    if day.max_minutes is None or longest <= day.max_minutes:
        return None
    time = _time_reason(day, day.max_minutes)
    if slowest is None or slowest[1] <= main_minutes:
        return time
    return SideTimeReason(time, *slowest)


def broken_by_cooking(
    made: Iterable[PreferredSideFields], side_recipes: SideRecipes, main_minutes: int = 0
) -> tuple[CandidateReason, ...]:
    """The rule of a day without cooking (#343), when something the day makes needs cooking: its main, at
    `main_minutes` (0 on a day that cooks none), or any of its side recipes, in the order given."""
    sides = tuple(
        (side.recipe_id, side_recipes.minutes[side.recipe_id])
        for side in made
        if isinstance(side, RecipeSideFields) and side_recipes.needs_cooking(side)
    )
    return (NoCookingReason(main_minutes or None, sides),) if main_minutes or sides else ()


def broken_by_sides(
    made: Iterable[PreferredSideFields], day: DayRules, side_recipes: SideRecipes
) -> tuple[CandidateReason, ...]:
    """The time rule, when the longest of the side recipes a leftovers day or a freezer day makes is over the day's
    limit. It names that side, the first of them when several take as long."""
    time = _time_broken(day, 0, made, side_recipes)
    return () if time is None else (time,)


def broken_rules(
    recipe: Candidate,
    day: DayRules,
    rules: Rules,
    nearby: _Nearby,
    side_recipes: SideRecipes,
    made: Iterable[PreferredSideFields] | None = None,
) -> tuple[CandidateReason, ...]:
    """The rules a recipe would break on a day, in the API's order: the rules `propose` checks, seen from one recipe.

    A recipe that isn't one of the day's candidates breaks the special rule, either way round. A gap names the
    recipe's own main protein or family. `nearby` is what is planned around the day (`nearby_of`). `made` is the sides
    the day has, when it already has the recipe: they are what counts for the time.
    """
    broken = _broken(recipe, day, rules, nearby, side_recipes, made)
    reasons: list[CandidateReason] = [] if broken.time is None else [broken.time]
    if not _is_candidate(recipe, day):
        if day.special_tag is None:
            reasons.append(SpecialRecipeReason(tags=recipe.special_tags))
        else:
            reasons.append(MissingTagReason(tag=day.special_tag))
    if broken.protein_gap and recipe.protein_id is not None:
        reasons.append(ProteinGapReason(ingredient_ids=(recipe.protein_id,)))
    if broken.protein_family_gap and recipe.family_id is not None:
        reasons.append(ProteinFamilyGapReason(protein_family_ids=(recipe.family_id,)))
    if broken.recipe_gap:
        reasons.append(RecipeGapReason())
    return tuple(reasons)


def rank(
    candidates: Sequence[Candidate],
    day: DayRules,
    *,
    rules: Rules,
    nearby: _Nearby,
    side_recipes: SideRecipes,
    shopping: Shopping | None = None,
    freshness: Freshness = Freshness(),
) -> list[tuple[Candidate, tuple[CandidateReason, ...]]]:
    """Every candidate with the rules it would break on the day: fewest broken rules first, then the ones the day's
    freshness preference favours (`Freshness`). Candidates equal on both keep the order they are given in."""
    checked = [(recipe, broken_rules(recipe, day, rules, nearby, side_recipes)) for recipe in candidates]
    return sorted(checked, key=lambda pair: (len(pair[1]), freshness.tier(pair[0], day.day, shopping)))


def prefer_fresh(
    passing: Sequence[Candidate], day: date, *, shopping: Shopping | None, freshness: Freshness = Freshness()
) -> list[Candidate]:
    """The candidates the day's freshness preference favours, in the order given; all of them when it has none, or
    when none is favoured. It only narrows the list, so it never empties it."""
    best = min((freshness.tier(recipe, day, shopping) for recipe in passing), default=0)
    return [recipe for recipe in passing if freshness.tier(recipe, day, shopping) == best]


def propose(
    days: Sequence[DayRules],
    candidates: Sequence[Candidate],
    *,
    rules: Rules,
    history: History,
    servings: int,
    random: Random,
    kept: Sequence[Planned] = (),
    freezer: RunningStock | None = None,
    eaten: Mapping[date, int] | None = None,
    shopping: Shopping | None = None,
    freshness: Freshness = Freshness(),
    ready: ReadyStock | None = None,
    side_recipes: SideRecipes = SideRecipes(),
    feeders: Sequence[Feeder] = (),
    had: Mapping[date, PlanDayFields] | None = None,
    sources: Collection[date] = (),
) -> list[PlanDayFields]:
    """
    A proposal for each day, in date order.

    A cooking day gets a dinner picked at random among the day's candidates that pass every rule, with the best
    freezer coverage, and that the day's freshness preference favours (`prefer_fresh`; `shopping` None for none). A
    day where none passes gets no dinner, flagged No suitable option with the rules that ruled them out. A leftovers
    day gets no dinner of its own and keeps its servings for the day it eats from, and a day with nothing to plan
    gets nothing; neither is flagged, and neither counts for a gap. A day's servings are its more-servings event's, or
    `servings`.

    The candidates on an ordinary day are the mains without a special tag, and on a special day the mains with its
    tag. `history` holds what was planned before the plan, and `kept` the plan's days that keep their dinner when only
    some days are proposed again; the days proposed here count too. A gap is kept towards the days on both sides.
    Candidates are picked in the order given, so a seeded `random` gives the same plan.

    With a `freezer` (the stock the plan's other days leave), the pick is among the passing candidates with the best
    freezer coverage at the servings they would end up with, then the favoured ones by freshness (`prefer_fresh`;
    `shopping` None for none). The packs of the one picked are claimed for the days after it, at those servings; the
    pack changes its extra, never its own servings (`settle`). A leftover-friendly dinner gets an extra when
    `rules.always_make_leftovers` is on: a box in the freezer, or one of the next days in `days` that has no event,
    which then becomes its leftovers day (`leftovers_of`), so the day after it is planned as usual. `eaten` holds the
    servings that leftovers days of events outside `days` already eat from a day. A day that an event takes leftovers
    from has to cook, so it never becomes a leftovers day (#457): `sources` holds those days, also for events after the
    plan's last day.

    With `ready` (the household's ready-made meals that no day reserves), a day where no recipe passes gets boxes of one
    recipe that cover its servings instead of being flagged, if there are any (#239): a freezer day, not a cooking day,
    so it counts for no gap, takes no packs and doesn't call `prefer_fresh`. The recipe has to be one of the day's
    candidates (a main, and with the tag on a special day), but its cooking time and the gaps don't apply.

    `side_recipes` keeps a cooking day from getting a recipe whose sides take longer than its limit (#361), and a day
    from becoming a leftovers day when the sides it would then make do (#340).

    A day without cooking (`DayRules.wants_food`, #343) gets the first of these that its sides don't rule out:
    leftovers, ready-made meals, a main with a cooking time of 0. The leftovers are those of a cooking day proposed
    here, which prefers a recipe this day can eat and is cooked bigger for it whatever `rules.always_make_leftovers`
    says, or of one of the `feeders`, the nearest first; each feeds one such day. `had` holds the days as they
    were, since the sides a day has for a recipe decide whether it can eat it.
    """
    had = had or {}
    nearby = _Nearby()
    for planned, latest in (
        (nearby.recipes, history.recipes),
        (nearby.proteins, history.proteins),
        (nearby.families, history.families),
    ):
        for key, day in latest.items():
            planned[key].append(day)
    for planned_day in kept:
        nearby.add(planned_day.day, planned_day.recipe_id, planned_day.protein_id, planned_day.family_id)

    by_day = {day.day: day for day in days}
    # What leftovers days of events eat from each day, which the cooking day is cooked bigger by.
    fixed_by_day: dict[date, int] = defaultdict(int, eaten or {})
    for day in days:
        if day.kind == LEFTOVERS and day.leftovers_from is not None:
            fixed_by_day[day.leftovers_from] += day.servings or servings
    must_cook = {*sources, *fixed_by_day}
    # The days the planner has turned into leftovers days so far: the day, the cooking day and the servings.
    reserved: dict[date, tuple[date, int]] = {}

    def free_after(cooking_day: date) -> list[date]:
        """The days within the fridge window after the cooking day that are still to be proposed here and are free."""
        window = [cooking_day + timedelta(days=offset) for offset in range(1, FRIDGE_DAYS + 1)]
        return [
            day
            for day in window
            if day in by_day
            and by_day[day].kind == COOK
            and not by_day[day].has_event
            and day not in reserved
            and day not in must_cook
        ]

    def feeds(recipe: Candidate, cooking_day: date) -> Extra:
        """The day without cooking that would eat the recipe's leftovers, if it is cooked on this day."""
        if not recipe.leftover_friendly or fixed_by_day[cooking_day]:
            return NO_EXTRA
        for offset in range(1, FRIDGE_DAYS + 1):
            eater = by_day.get(cooking_day + timedelta(days=offset))
            if eater is None or not eater.wants_food or eater.day in reserved:
                continue
            if side_recipes.fit_without_cooking(recipe, had=had.get(eater.day)):
                return Extra(DAY, eater.servings or servings, eater.day)
        return NO_EXTRA

    unused = sorted(feeders, key=lambda feeder: feeder.day, reverse=True)

    def fed_by(day: date) -> date | None:
        """The feeder whose leftovers this day without cooking eats, which then feeds no other day."""
        for feeder in unused:
            if 1 <= (day - feeder.day).days <= FRIDGE_DAYS and side_recipes.fit_without_cooking(
                feeder.recipe, cooked=feeder.sides, had=had.get(day)
            ):
                unused.remove(feeder)
                return feeder.day
        return None

    def settled(recipe: Candidate, day: DayRules, own_servings: int) -> Settled:
        return settle(
            leftover_friendly=recipe.leftover_friendly,
            freezable=recipe.freezable,
            own=own_servings,
            fixed=fixed_by_day[day.day],
            day_servings=servings,
            make_leftovers=rules.always_make_leftovers,
            free=[free for free in free_after(day.day) if side_recipes.fit_leftovers(recipe, by_day[free].max_minutes)],
            fit=(lambda total: None) if freezer is None else (lambda total: freezer.fit(recipe.id, total)),
            feeds=feeds(recipe, day.day),
        )

    proposed: list[PlanDayFields] = []
    for day in sorted(days, key=lambda rule: rule.day):
        own_servings = day.servings or servings
        if day.day in reserved:
            source, eating = reserved[day.day]
            proposed.append(PlanDayFields(day=day.day, dinner=None, leftovers_servings=eating, leftovers_of=source))
            continue
        if day.kind == NONE:
            proposed.append(PlanDayFields(day=day.day, dinner=None))
            continue
        if day.kind == LEFTOVERS:
            proposed.append(PlanDayFields(day=day.day, dinner=None, leftovers_servings=own_servings))
            continue
        if day.no_cooking and (source := fed_by(day.day)) is not None:
            proposed.append(
                PlanDayFields(day=day.day, dinner=None, leftovers_servings=own_servings, leftovers_of=source)
            )
            continue
        checked = [
            (recipe, _broken(recipe, day, rules, nearby, side_recipes))
            for recipe in _candidates_of(day, candidates)
            if can_have(recipe, day, side_recipes)
        ]
        passing = [recipe for recipe, broken in checked if not broken.any]
        # The ready-made meals are the last resort, but on a day without cooking they come before a recipe.
        meals = None
        if ready is not None and (day.no_cooking or not passing):
            meals = ready.take(own_servings, ready_recipes(day, candidates, side_recipes, had.get(day.day)))
        if meals is not None or not passing:
            proposed.append(
                PlanDayFields(day=day.day, dinner=None, no_suitable_option=_reasons(day, checked))
                if meals is None
                else PlanDayFields(day=day.day, dinner=None, meals=meals)
            )
            continue
        # A day without cooking after this one eats first: a recipe it can eat goes before freezer coverage.
        passing = [recipe for recipe in passing if feeds(recipe, day.day) != NO_EXTRA] or passing
        if freezer is not None:
            ranks = {
                recipe.id: COVERAGE_RANK[freezer.coverage(recipe.id, settled(recipe, day, own_servings).total)]
                for recipe in passing
            }
            best = min(ranks.values())
            passing = [recipe for recipe in passing if ranks[recipe.id] == best]
        # Freshness ranks after coverage: it only narrows what they left, never empties it.
        recipe = random.choice(prefer_fresh(passing, day.day, shopping=shopping, freshness=freshness))
        result = settled(recipe, day, own_servings)
        if freezer is not None:
            freezer.claim(recipe.id, result.total)
        if result.extra.use == DAY and result.extra.day is not None:
            reserved[result.extra.day] = (day.day, result.extra.servings)
        nearby.add(day.day, recipe.id, recipe.protein_id, recipe.family_id)
        proposed.append(
            PlanDayFields(
                day=day.day,
                dinner=PlanDinnerFields(
                    recipe_id=recipe.id,
                    recipe_name=recipe.name,
                    servings=result.own,
                    extra_freezer_servings=result.extra.servings if result.extra.use == FREEZER else None,
                ),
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


def _made(day: PlanDayFields) -> tuple[PreferredSideFields, ...]:
    """The sides a day makes: its dinner's, or those a leftovers day or a freezer day makes itself."""
    if day.dinner is not None:
        return day.dinner.sides
    return tuple(side.side for side in day.sides if not side.leftovers)


def eating_sides(
    eating: Eating,
    recipe: Candidate,
    *,
    days: Sequence[PlanDayFields],
    candidates: Mapping[UUID, Candidate],
    side_ingredient_ids: Mapping[UUID, frozenset[UUID]],
    side_recipes: SideRecipes,
    max_minutes: int | None,
    random: Random,
) -> tuple[DaySide, ...]:
    """
    The sides a leftovers day or a freezer day starts with, or the same day's sides brought in line with a cooking day
    whose varied side was replaced. `recipe` is the main it eats, and `days` its plan's days.

    A leftovers day gets the sides its cooking day has: a leftover-friendly side recipe as leftovers, and the others
    made that day. A varied side that is made that day is picked anew among all of the recipe's: one that fits the day's
    limit if any does, preferably one that reuses an ingredient the plan already needs, as `pick_sides` prefers it. What
    only the cooking day's own varied side brings doesn't count there. A freezer day makes all of its sides: the always
    served ones, and a varied one picked the same way. When the planner picked its meals, it goes without the sides that
    take longer than its limit, and without a varied one when none fits.

    A day whose sides were picked for this recipe keeps them, except a varied side eaten as leftovers that the cooking
    day no longer has while it has another: the day gets a varied side again as above.
    """
    varied = _varied(recipe)
    cooked = None if eating.cooking_day is None else eating.cooked
    sides: list[DaySide]
    if eating.picked:
        sides = [side for side in eating.day.sides if side not in _replaced(eating, varied)]
        if any(side.side in varied for side in sides):
            return tuple(sides)
    else:
        sides = [
            DaySide(side.side, leftovers=cooked is not None and side_recipes.is_friendly(side.side))
            for side in recipe.sides
            if side.always
            and (cooked is None or side.side in cooked)
            and (not eating.by_planner or side_recipes.within(side.side, max_minutes))
        ]
    if cooked is not None:
        cooked_varied = [side for side in varied if side in cooked]
        if not cooked_varied:
            return tuple(sides)
        if friendly := [side for side in cooked_varied if side_recipes.is_friendly(side)]:
            return (*sides, *(DaySide(side, leftovers=True) for side in friendly))
    options = [side for side in varied if side_recipes.within(side, max_minutes)]
    if not options and not eating.by_planner:
        options = varied
    if not options:
        return tuple(sides)
    cooking_day = None if eating.cooking_day is None else eating.cooking_day.day
    return pick_varied(
        eating.day.day,
        sides,
        options,
        varied,
        days=days,
        candidates=candidates,
        side_ingredient_ids=side_ingredient_ids,
        random=random,
        cooking_day=cooking_day,
    )


def pick_varied(
    eating_day: date,
    sides: Sequence[DaySide],
    options: Sequence[PreferredSideFields],
    varied: Collection[PreferredSideFields],
    *,
    days: Sequence[PlanDayFields],
    candidates: Mapping[UUID, Candidate],
    side_ingredient_ids: Mapping[UUID, frozenset[UUID]],
    random: Random,
    cooking_day: date | None = None,
) -> tuple[DaySide, ...]:
    """`sides`, the others that `eating_day` has, with one of `options` made that day: preferably one that reuses an
    ingredient the plan already needs, as `pick_sides` prefers it. What only the varied side of the `cooking_day` it
    eats from brings doesn't count."""
    needed: set[UUID] = set()
    for day in days:
        main = None if day.dinner is None else candidates.get(day.dinner.recipe_id)
        needed |= frozenset() if main is None else main.ingredient_ids
        made = _made(day)
        if day.day == eating_day:
            made = tuple(side.side for side in sides if not side.leftovers)
        elif day.day == cooking_day:
            made = tuple(side for side in made if side not in varied)
        for side in made:
            needed |= side_ingredients(side, side_ingredient_ids)
    reusing = [side for side in options if side_ingredients(side, side_ingredient_ids) & needed]
    return (*sides, DaySide(random.choice(reusing or options)))


def varied_without_cooking(
    recipe: Candidate, sides: Iterable[DaySide], side_recipes: SideRecipes, max_minutes: int = 0
) -> tuple[list[DaySide], list[PreferredSideFields]] | None:
    """On a day without cooking (#343): the day's sides without the varied one it makes that needs cooking, and the
    recipe's varied sides that don't, one of which it gets instead. None when there is nothing to change. With
    `max_minutes` the same for a day with that limit, and a side that takes longer (#373)."""
    sides = list(sides)
    varied = _varied(recipe)
    cooked = [
        side
        for side in sides
        if not side.leftovers and side.side in varied and not side_recipes.within(side.side, max_minutes)
    ]
    options = [side for side in varied if side_recipes.within(side, max_minutes)]
    if not cooked or not options:
        return None
    return [side for side in sides if side not in cooked], options


@dataclass(frozen=True)
class KeptSides:
    """The sides of a dinner that stays when its day's events change (#373). With `options`, the varied side the day had
    doesn't fit any more: `sides` are the others, and the day gets one of the options (`pick_varied`)."""

    sides: tuple[DaySide, ...]
    options: tuple[PreferredSideFields, ...] = ()


def keeps(
    recipe: Candidate,
    sides: Sequence[DaySide],
    before: DayRules,
    after: DayRules,
    side_recipes: SideRecipes,
    *,
    cooked: bool = False,
    leftovers: bool = False,
) -> KeptSides | None:
    """Whether a day keeps what it eats when its events change its rules from `before` to `after` (#373), and with which
    sides. None when it has to be picked again: it breaks the day's time limit, its special tag or its rule about
    cooking, and it didn't before. A shorter time limit counts also when the dinner was over the old one. The gaps never
    count.

    `recipe` is the main the day eats: it cooks it (`cooked`), or eats it as another day's `leftovers`, or as ready-made
    meals. Leftovers of a special recipe suit an ordinary day, since the planner gives them to one."""
    if not _is_candidate(recipe, after) and not (leftovers and after.special_tag is None):
        # A special day's rule and an ordinary day's are two rules: breaking one before doesn't excuse the other.
        if _is_candidate(recipe, before) or (before.special_tag is None) != (after.special_tag is None):
            return None
    on_recipe = {side.side for side in recipe.sides}
    made = [side.side for side in sides if not side.leftovers and side.side in on_recipe]
    minutes = recipe.cooking_minutes if cooked else 0

    limit = after.side_minutes
    if limit is None or (minutes <= limit and all(side_recipes.within(side, limit) for side in made)):
        return KeptSides(tuple(sides))
    # It doesn't fit, but it didn't before either: the limit isn't shorter than it was. A day without cooking had the
    # strictest rule there is.
    if before.no_cooking or (not after.no_cooking and before.max_minutes is not None and limit >= before.max_minutes):
        return KeptSides(tuple(sides))
    found = varied_without_cooking(recipe, sides, side_recipes, limit)
    if minutes > limit or found is None:
        return None
    others, options = found
    if not all(
        side.leftovers or side.side not in on_recipe or side_recipes.within(side.side, limit) for side in others
    ):
        return None
    return KeptSides(tuple(others), tuple(options))


def _replaced(eating: Eating, varied: Collection[PreferredSideFields]) -> list[DaySide]:
    """The varied sides the day has stored as leftovers that its cooking day has replaced with another."""
    if eating.cooking_day is None or not any(side in varied for side in eating.cooked):
        return []
    return [
        side for side in eating.day.sides if side.leftovers and side.side in varied and side.side not in eating.cooked
    ]


def outdated(eating: Eating, recipe: Candidate) -> bool:
    """Whether the day's sides have to be picked again (`eating_sides`): none were picked for what it eats now, or its
    cooking day has replaced a varied side that it eats as leftovers."""
    return not eating.picked or bool(_replaced(eating, _varied(recipe)))


def pick_sides(
    days: Sequence[PlanDayFields],
    candidates: Sequence[Candidate],
    *,
    side_recipes: Mapping[UUID, frozenset[UUID]],
    random: Random,
    only: Collection[date] | None = None,
    limits: Mapping[date, int | None] = MappingProxyType({}),
    side_times: SideRecipes = SideRecipes(),
) -> list[PlanDayFields]:
    """
    The sides of each dinner, in date order: all of its recipe's always served sides, then one of its varied sides when
    it has any. A dinner whose recipe has no sides gets none.

    A varied side that reuses an ingredient the plan already needs is preferred: one on a line of any of the period's
    dinners, brought by an always served side of any of them, or by a varied side picked for an earlier day. Among
    those, or among all the recipe's varied sides when none reuses one, the pick is random, in the order the recipe
    lists them, so a seeded `random` gives the same sides. `side_recipes` holds each side recipe's lines' ingredients.

    With `only`, just those days get a pick, when some days are proposed again: the other days keep their sides, and
    what their sides bring counts as needed, and so does what a leftovers day or a freezer day makes itself. Those days
    get no pick here: theirs follows what they eat (`eating_sides`).

    `limits` holds the longest a side may take on each day (`DayRules.side_minutes`), none for a day left out. A varied
    side is picked among those that fit it, by `side_times` (#361), or among the quickest when none does.
    """
    by_id = {candidate.id: candidate for candidate in candidates}
    planned = [by_id.get(day.dinner.recipe_id) if day.dinner else None for day in days]
    needed: set[UUID] = set().union(*(recipe.ingredient_ids for recipe in planned if recipe is not None))
    always: list[tuple[PreferredSideFields, ...]] = []
    for day, recipe in zip(days, planned, strict=True):
        if only is not None and day.day not in only:
            has = _made(day)
        else:
            has = () if recipe is None else tuple(side.side for side in recipe.sides if side.always)
        always.append(has)
        for side in has:
            needed |= side_ingredients(side, side_recipes)
    with_sides: list[PlanDayFields] = []
    for day, recipe, sides in zip(days, planned, always, strict=True):
        picks = only is None or day.day in only
        if not picks or day.dinner is None or recipe is None or not recipe.sides:
            with_sides.append(day)
            continue
        if varied := _varied(recipe):
            varied = side_times.fitting(varied, limits.get(day.day))
            reusing = [side for side in varied if side_ingredients(side, side_recipes) & needed]
            side = random.choice(reusing or varied)
            needed |= side_ingredients(side, side_recipes)
            sides = (*sides, side)
        with_sides.append(replace(day, dinner=replace(day.dinner, sides=sides)))
    return with_sides
