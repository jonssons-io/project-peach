"""Plan service — starting a plan (the planner's draft), confirming it, discarding it, editing it by hand (a day's side
or dinner, swapping two days, re-rolling a day, taking a dinner away), and following a change to a day's events: its
dinner stays when it can, and the day is proposed again when it can't."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Awaitable, Callable, Collection, Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from random import Random
from types import MappingProxyType
from uuid import UUID

from app.generated.models import (
    ClearPlansChanges,
    ConfirmPlanChanges,
    CurrentPlans,
    FreezerMode,
    IngredientSideChoice,
    Plan,
    PlanDay,
    PlanDayDinnerInput,
    PlanDayExtraInput,
    PlanDaySidesInput,
    PlanInput,
    PlanLengthSuggestion,
    PlanSwap,
    ProblemCode,
    RecipeSideChoice,
    SlotCandidate,
    StartPlanChanges,
    UnusedBought,
)
from app.repositories.protocols import (
    CONFIRMED_STATUSES,
    PLAN_STATUSES,
    DaySide,
    EventRepositoryProtocol,
    FreezerMealRepositoryProtocol,
    FreezerPackRepositoryProtocol,
    IngredientRepositoryProtocol,
    IngredientSideFields,
    LimitedTimeReason,
    NoCookingReason,
    PlanDayFields,
    PlanDinnerFields,
    PlannedBoxFields,
    PlanRepositoryProtocol,
    PreferredSideFields,
    ProteinFamilyGapReason,
    ProteinGapReason,
    RecipeGapReason,
    RecipeRepositoryProtocol,
    RecipeSideFields,
    SettingsRepositoryProtocol,
    SlotReason,
    SpecialReason,
    StoredDeduction,
    StoredEvent,
    StoredFreezerPack,
    StoredPlan,
    StoredRecipe,
    StoredSettings,
    WeekdayTimeReason,
)
from app.services.by_hand import (
    NOT_COOKING_DAY,
    NOT_COOKING_ITS_OWN,
    PAST_DAY,
    Refusal,
    SideChoice,
    SwapDays,
    can_be_leftovers,
    needs_cooking_refusal,
    past_day_refusal,
    replacements,
    same_day_refusal,
    sides_refusal,
    starts_as_leftovers,
    swap_dates,
)
from app.services.calendar_trigger import CalendarSyncTriggerProtocol, NoCalendarSync
from app.services.errors import conflict, not_found, unprocessable
from app.services.extras import DAY, FREEZER, FRIDGE_DAYS, MEAL_MAX, NO_EXTRA, Extra, Settled, settle
from app.services.extras import NONE as NO_USE
from app.services.household import Household
from app.services.leftovers import (
    NOT_COOKING,
    Eating,
    cooks,
    eating_days,
    has_own_dinner,
    may_eat_extra,
    planner_eaters,
    side_servings_made,
)
from app.services.packs import (
    COVERAGE_RANK,
    Need,
    RunningStock,
    Stock,
    Taken,
    assign,
    claimed_totals,
    copy_of,
    coverage_of,
    has_unclaimed,
    needs_of,
    pack_offer,
    stock_of,
)
from app.services.plan_length import MAX_PLAN_DAYS, amounts_per_serving, freezer_dinners, suggested_days
from app.services.plan_merge import Changes, changes, changes_of, cleared, merge
from app.services.planner import (
    COOK,
    NONE,
    Candidate,
    CandidateReason,
    DayRules,
    Feeder,
    Freshness,
    History,
    MissingTagReason,
    Planned,
    Rules,
    Shopping,
    SideRecipes,
    SideTimeReason,
    SpecialRecipeReason,
    broken_by_cooking,
    broken_by_sides,
    broken_rules,
    can_arrive,
    can_have,
    days_of,
    eating_sides,
    event_rules,
    keeps,
    nearby_of,
    outdated,
    pick_sides,
    pick_varied,
    prefer_fresh,
    propose,
    rank,
    ready_recipes,
    varied_without_cooking,
)
from app.services.ready_meals import ReadyStock
from app.services.recipes import main_protein
from app.services.settings import DEFAULT_SETTINGS
from app.services.shopping import ShoppingService
from app.services.shopping_build import NewPack, PlanSpan, Wanted, build_wanted, dinner_lines
from app.services.shopping_leftovers import Standing, unused_bought, unused_ingredients
from app.services.sides import DinnerSide, MadeSide, dinner_parts, made_for, rounded, served, side_amount, side_servings
from app.services.thaw_moments import thawing
from app.weekdays import WEEKDAYS

DRAFT = "draft"
ACTIVE = "active"
# The household's hand-added days (#135): a plan with a row only for each day that has a dinner, never shown as a plan.
HAND = "hand"
# The plan a hand-added day is read against when the household has none yet.
NO_PLAN = UUID(int=0)
MAX_LIST_DAYS = 100

NOT_FOUND = "Plan not found."
DAY_NOT_FOUND = "The plan has no day {day}: it runs from {first_day} to {last_day}."
NO_DINNER = "{day} has no dinner, so it has no side."
NOT_A_SIDE = "side is not one of the preferred sides of {recipe}."
NOT_A_MAIN = "recipeId is not one of the household's main recipes."
RANGE_ORDER = "to is before from."
RANGE_TOO_LONG = "The range is at most {limit} days, from and to counted."
BAD_PROTEIN = "protein is an ingredient's id, none or unclaimed."
NO_PASSING_RECIPE = "No other main recipe passes every rule of {day}."
NO_EXTRA_TO_PLACE = (
    "{day} has no extra servings to place: its recipe isn't leftover friendly, and nothing eats from it."
)
NOT_FREEZABLE = "{recipe} isn't tagged freezable, so its extra can't go to the freezer."
EXTRA_DAY_OUT_OF_REACH = "{chosen} isn't a day of the plan 1 or 2 days after {day}."
EXTRA_DAY_HAS_EVENT = "{chosen} has an event, so it can't eat leftovers the planner makes."
EXTRA_DAY_EATS_OTHERS = "{chosen} already eats another day's leftovers."
EXTRA_DAY_IS_A_SOURCE = "{chosen} is the cooking day of leftovers days, so it can't eat leftovers itself."
WITHOUT_PROTEIN = "none"
UNCLAIMED = "unclaimed"


@dataclass(frozen=True)
class WaysOut:
    """What the household can do about a side that needs cooking on a day without cooking: the sides that can replace
    it, and whether it can be eaten as leftovers itself."""

    replacements: tuple[DaySide, ...] = ()
    can_be_leftovers: bool = False


def _check_period(first_day: date, last_day: date, today: date) -> None:
    """422 for a period no plan can be started for."""
    if first_day < today:
        raise unprocessable(f"firstDay is before today ({today.isoformat()}).")
    if last_day < first_day:
        raise unprocessable("lastDay is before firstDay.")
    if (last_day - first_day).days + 1 > MAX_PLAN_DAYS:
        raise unprocessable(f"A plan has at most {MAX_PLAN_DAYS} days.")


def _changes_json(changed: Changes) -> dict:
    return {
        "replacedDates": changed.replaced,
        "laterDates": changed.later,
        "handAddedDates": changed.hand_added,
    }


def _slot_rule(reason: SlotReason, solved: Mapping[UUID, WaysOut] = MappingProxyType({})) -> dict:
    """A rule as the API shows it. `solved` is the ways out for each side recipe that `NoCookingReason` names."""
    match reason:
        case LimitedTimeReason(max_minutes=minutes):
            return {"rule": "limitedTime", "maxMinutes": minutes}
        case WeekdayTimeReason(max_minutes=minutes):
            return {"rule": "weekdayTime", "maxMinutes": minutes}
        case NoCookingReason(main_minutes=minutes, sides=sides):
            return {
                "rule": "noCooking",
                "mainCookingMinutes": minutes,
                "sides": [
                    {"recipeId": recipe_id, "cookingMinutes": side, **_ways_out_json(solved.get(recipe_id, WaysOut()))}
                    for recipe_id, side in sides
                ],
            }
        case SpecialReason(tag=tag):
            return {"rule": "special", "tag": tag}
        case ProteinGapReason(ingredient_ids=ids):
            return {"rule": "proteinGap", "ingredientIds": list(ids)}
        case ProteinFamilyGapReason(protein_family_ids=ids):
            return {"rule": "proteinFamilyGap", "proteinFamilyIds": list(ids)}
        case RecipeGapReason():
            return {"rule": "recipeGap"}


def _candidate(
    recipe: StoredRecipe, families: dict[UUID, UUID], fresh_ingredients: frozenset[UUID] = frozenset()
) -> Candidate:
    protein = main_protein(recipe.main_protein_ingredient_id, recipe.protein_ingredient_ids)
    return Candidate(
        id=recipe.id,
        name=recipe.name,
        cooking_minutes=recipe.cooking_minutes,
        special_tags=recipe.special_tags,
        protein_id=protein,
        family_id=None if protein is None else families.get(protein),
        ingredient_ids=frozenset(line.ingredient_id for line in recipe.lines),
        sides=recipe.sides,
        leftover_friendly=recipe.leftover_friendly,
        freezable=recipe.freezable,
        favourite=recipe.favourite,
        has_fresh=any(line.ingredient_id in fresh_ingredients for line in recipe.lines),
    )


def _side_key_json(side: PreferredSideFields) -> dict:
    match side:
        case IngredientSideFields(ingredient_id=ingredient_id):
            return {"kind": "ingredient", "ingredientId": ingredient_id}
        case RecipeSideFields(recipe_id=recipe_id):
            return {"kind": "recipe", "recipeId": recipe_id}


def _ways_out_json(ways: WaysOut) -> dict:
    return {
        "replacements": [{**_side_key_json(side.side), "leftovers": side.leftovers} for side in ways.replacements],
        "canBeLeftovers": ways.can_be_leftovers,
    }


def _sides_json(
    recipe: StoredRecipe | None,
    sides: Sequence[DaySide],
    servings: Mapping[PreferredSideFields, int],
    side_recipes: SideRecipes,
    as_leftovers: Collection[PreferredSideFields],
) -> dict:
    """A day's `sides`, with how much is made or eaten of each for its `servings` (of the main), whether the day has
    to cook it (never one it eats as leftovers), and whether it can be eaten as leftovers: the ones in
    `as_leftovers`."""
    leftovers = {side.side for side in sides if side.leftovers}
    shown = [] if recipe is None else served(recipe, [side.side for side in sides])
    answered = []
    for side in shown:
        eaten = side.side in leftovers
        made = {
            "always": side.always,
            "leftovers": eaten,
            "needsCooking": not eaten and side_recipes.needs_cooking(side.side),
            "canBeLeftovers": side.side in as_leftovers,
        }
        if isinstance(side.side, RecipeSideFields):
            made["servings"] = float(rounded(side_servings(recipe, side, servings[side.side])))
        else:
            amount = side_amount(recipe, side, servings[side.side])
            made["amount"] = None if amount is None else float(rounded(amount))
        answered.append({**_side_key_json(side.side), **made})
    return {"sides": answered}


def _side_fields(side: IngredientSideChoice | RecipeSideChoice) -> PreferredSideFields:
    match side:
        case IngredientSideChoice():
            return IngredientSideFields(ingredient_id=side.ingredient_id)
        case RecipeSideChoice():
            return RecipeSideFields(recipe_id=side.recipe_id)


def _candidate_rule(reason: CandidateReason, solved: Mapping[UUID, WaysOut] = MappingProxyType({})) -> dict:
    match reason:
        case MissingTagReason(tag=tag):
            return {"rule": "missingTag", "tag": tag}
        case SpecialRecipeReason(tags=tags):
            return {"rule": "specialRecipe", "tags": list(tags)}
        case SideTimeReason(time=time, recipe_id=recipe_id, cooking_minutes=minutes):
            return {**_slot_rule(time), "side": {"recipeId": recipe_id, "cookingMinutes": minutes}}
        case _:
            return _slot_rule(reason, solved)


def _rules(settings: StoredSettings) -> Rules:
    return Rules(
        max_cooking_minutes=settings.max_cooking_minutes,
        protein_gap_days=settings.protein_gap_days,
        protein_family_gap_days=settings.protein_family_gap_days,
        recipe_gap_days=settings.recipe_gap_days,
        favourite_recipe_gap_days=settings.favourite_recipe_gap_days,
        always_make_leftovers=settings.always_make_leftovers,
    )


def _planned_as(day: date, recipe_id: UUID, recipe: Candidate | None) -> Planned:
    if recipe is None:
        return Planned(day=day, recipe_id=recipe_id)
    return Planned(day=day, recipe_id=recipe_id, protein_id=recipe.protein_id, family_id=recipe.family_id)


@dataclass(frozen=True)
class _ProteinFilter:
    """Keep the recipes with this main protein, or with none (None)."""

    protein_id: UUID | None
    unclaimed: bool = False


def _protein_filter(protein: str | None) -> _ProteinFilter | None:
    """The `protein` query parameter: an ingredient's id, or `none`. 422 for anything else."""
    if protein is None:
        return None
    if protein == WITHOUT_PROTEIN:
        return _ProteinFilter(None)
    if protein == UNCLAIMED:
        return _ProteinFilter(None, unclaimed=True)
    try:
        return _ProteinFilter(UUID(protein))
    except ValueError:
        raise unprocessable(BAD_PROTEIN) from None


def to_model(
    plan: StoredPlan,
    events: Sequence[StoredEvent],
    broken: Mapping[date, Sequence[CandidateReason]] | None = None,
    packs: Mapping[date, Sequence[Taken]] | None = None,
    others: Sequence[PlanDayFields] = (),
    *,
    eating: Mapping[date, Eating] | None = None,
    eaters: Sequence[Eating] = (),
    recipes: Mapping[UUID, StoredRecipe] = MappingProxyType({}),
    today: date | None = None,
) -> Plan:
    """The plan as the API shows it. The day's events decide what each day is, as the plan is read (see `PlanDinner`): a
    no-dinner day has none, a leftovers day eats what its cooking day in this plan, or in `others` (`_outside_days`),
    cooks, and a freezer day eats the meals its event still reserves. Both have sides of their own (`Eating.sides`;
    `eating` is `eating_days`, when the caller has worked it out). A cooking day is cooked bigger by the servings of
    every leftovers day eating from it (`eaters` are those of another plan, for the hand-added days), and by its extra
    that goes to the freezer. Only a day that cooks can be flagged No suitable option.

    A leftovers day the planner made (`leftovers_of`) is read like an event's, while it has no event and its cooking
    day cooks. `broken` holds the rules each day breaks (`PlanService._broken`), and `packs` the freezer packs each day
    takes (`PlanService._assignment`). `recipes` holds the household's recipes: they say what a day makes of its sides
    and which of those it cooks, and the leftover friendly ones' dinners show an extra, `none` when nothing extra is
    cooked.

    `today` is for what the household can change with `setPlanDaySides` and `swapPlanDays` (#414, #430), or None for the
    hand-added days, which those can't reach: they list nothing."""
    broken = broken or {}
    packs = packs or {}
    by_day: dict[date, dict[str, StoredEvent]] = defaultdict(dict)
    for event in events:
        by_day[event.day][event.kind] = event
    if eating is None:
        eating = eating_days(plan.days, events, others)
    # The leftovers days that eat from this plan's days: its own, and `eaters`, another plan's.
    eating_here = [*eating.values(), *eaters]
    made_by_planner = planner_eaters(plan.days, events)
    event_sources = {
        event.source_day for event in events if event.kind == "needLeftovers" and event.source_day is not None
    } | {meal.cooking_day.day for meal in eaters if meal.cooking_day is not None}

    dinners: dict[date, dict | None] = {}
    for day in plan.days:
        eaten = eating.get(day.day)
        taken = packs.get(day.day, ())
        if eaten is not None:
            dinners[day.day] = _eaten_dinner(eaten, taken)
        elif has_own_dinner(day, by_day[day.day]):
            dinners[day.day] = _dinner(day.dinner.recipe_id, day.dinner.recipe_name, day.dinner.servings, packs=taken)
        else:
            dinners[day.day] = None
    for meal in eating_here:
        # A cooking day in `others` is cooked bigger as that plan is read, not here.
        if meal.cooking_day is not None and (cooked := dinners.get(meal.cooking_day.day)) is not None:
            cooked["servings"] += meal.servings
    for day in plan.days:
        dinner = dinners[day.day]
        if dinner is None or not cooks(day, by_day[day.day]) or dinner["leftoversOf"] is not None:
            continue
        eaters = made_by_planner.get(day.day, [])
        freezer = day.dinner.extra_freezer_servings or 0
        if day.day in event_sources:
            continue
        if eaters:
            dinner["extra"] = {"use": DAY, "servings": sum(d.leftovers_servings for d in eaters), "date": eaters[0].day}
        elif freezer:
            dinner["servings"] += freezer
            dinner["extra"] = {"use": FREEZER, "servings": freezer, "date": None}
        elif day.dinner.recipe_id in recipes and recipes[day.dinner.recipe_id].leftover_friendly:
            dinner["extra"] = {"use": NO_USE, "servings": 0, "date": None}
    side_recipes = SideRecipes.of(recipes.values())
    solved: dict[date, dict[UUID, WaysOut]] = defaultdict(dict)
    for day in plan.days:
        dinner = dinners[day.day]
        if dinner is None:
            continue
        eaten = eating.get(day.day)
        if eaten is not None:
            sides, servings = eaten.sides, dict.fromkeys((side.side for side in eaten.sides), eaten.servings)
        else:
            sides = [DaySide(side) for side in day.dinner.sides]
            servings = side_servings_made(
                day.dinner,
                [meal for meal in eating_here if meal.cooking_day is not None and meal.cooking_day.day == day.day],
            )
        recipe = recipes.get(dinner["recipeId"])
        cooked = () if eaten is None else eaten.cooked
        as_leftovers: frozenset[PreferredSideFields] = frozenset()
        if today is not None and recipe is not None:
            as_leftovers = can_be_leftovers(day.day, recipe, sides, cooked, today)
            for reason in broken.get(day.day, ()):
                if isinstance(reason, NoCookingReason):
                    for recipe_id, _ in reason.sides:
                        side = RecipeSideFields(recipe_id=recipe_id)
                        solved[day.day][recipe_id] = WaysOut(
                            replacements(day.day, side, recipe, sides, cooked, side_recipes, today),
                            can_be_leftovers=side in as_leftovers,
                        )
        dinner.update(_sides_json(recipe, sides, servings, side_recipes, as_leftovers))
    swaps: Mapping[date, Sequence[date]] = {}
    if today is not None:
        mains = {day.dinner.recipe_id for day in plan.days if day.dinner is not None} & recipes.keys()
        swaps = swap_dates(
            plan.days,
            SwapDays(plan.first_day, plan.last_day, by_day, today),
            {recipe_id: _candidate(recipes[recipe_id], {}) for recipe_id in mains},
            side_recipes,
        )

    return Plan.model_validate(
        {
            "id": plan.id,
            "firstDay": plan.first_day,
            "lastDay": plan.last_day,
            "status": plan.status,
            "keepLaterDinners": plan.keep_later_dinners if plan.status == DRAFT else None,
            "keepHandAddedDinners": plan.keep_hand_added_dinners if plan.status == DRAFT else None,
            "days": [
                {
                    "date": day.day,
                    "dinner": dinners[day.day],
                    "noSuitableOption": None
                    if day.no_suitable_option is None or by_day[day.day].keys() & NOT_COOKING
                    else {"reasons": [_slot_rule(reason) for reason in day.no_suitable_option]},
                    "brokenRules": [_candidate_rule(reason, solved[day.day]) for reason in broken.get(day.day, ())],
                    "swapDates": swaps.get(day.day, ()),
                }
                for day in plan.days
            ],
        }
    )


def _day(plan: StoredPlan, day: date) -> PlanDayFields:
    return next(planned for planned in plan.days if planned.day == day)


def _dinner(
    recipe_id: UUID | None,
    recipe_name: str,
    servings: int,
    *,
    leftovers_of: date | None = None,
    packs: Sequence[Taken] = (),
) -> dict:
    return {
        "recipeId": recipe_id,
        "recipeName": recipe_name,
        "servings": servings,
        "leftoversOf": leftovers_of,
        "fromFreezer": [],
        "extra": None,
        "packs": [
            {
                "packId": pack.pack_id,
                "ingredientId": pack.ingredient_id,
                "size": pack.size,
                "deducted": pack.deducted,
                "amount": pack.amount,
            }
            for pack in packs
        ],
    }


def _eaten_dinner(eaten: Eating, packs: Sequence[Taken]) -> dict:
    """The dinner of a leftovers day, or of a freezer day (an event's, or the planner's) with the meals it eats."""
    return {
        **_dinner(
            eaten.recipe_id,
            eaten.recipe_name,
            eaten.servings,
            leftovers_of=None if eaten.cooking_day is None else eaten.cooking_day.day,
            packs=packs,
        ),
        "fromFreezer": [
            {"mealId": meal.id, "recipeId": meal.recipe_id, "recipeName": meal.recipe_name, "servings": meal.servings}
            for meal in eaten.meals
        ],
    }


def _outside_days(plan: StoredPlan, active: StoredPlan | None, hand: StoredPlan | None) -> list[PlanDayFields]:
    """The days outside `plan` that its leftovers days may eat from: the hand-added days, and for a draft the active
    plan's days that confirming it keeps."""
    days = [] if hand is None else [day for day in hand.days if not plan.first_day <= day.day <= plan.last_day]
    if plan.status == DRAFT and active is not None:
        days += [
            day
            for day in active.days
            if day.day < plan.first_day or (plan.keep_later_dinners and day.day > plan.last_day)
        ]
    return days


class _Unread:
    """Not read yet, where None means there is none."""


_UNREAD = _Unread()


@dataclass(frozen=True)
class _Setup:
    """What the planner needs from the household: its rules, default servings, each protein's family, the mains and
    each side recipe's ingredients."""

    rules: Rules
    servings: int
    families: dict[UUID, UUID]
    candidates: list[Candidate]
    side_recipes: dict[UUID, frozenset[UUID]]
    side_times: SideRecipes = SideRecipes()


@dataclass(frozen=True)
class EatenDinner:
    """A leftovers day or a freezer day, for its calendar entry: the names of what it eats and of the sides it makes, in
    the order the plan shows them."""

    day: date
    recipe_id: UUID | None
    from_freezer: bool
    eats: tuple[str, ...]
    makes: tuple[str, ...]


@dataclass(frozen=True)
class NotCookingDays:
    """The active plan's days that cook no main, for their calendar entries: the leftovers days and freezer days, and
    the days without a dinner. No day is in both."""

    eaten: tuple[EatenDinner, ...] = ()
    without_dinner: tuple[date, ...] = ()


@dataclass(frozen=True)
class _Claim:
    """A day that takes packs: a cooking day's recipe at the servings the day is cooked at (its own and its leftovers
    days'), and its sides. A side made for another number of servings is a `MadeSide`. A leftovers day or a freezer day
    has the recipe it eats, at 0 servings since it isn't cooked, and the sides it makes itself (#340)."""

    plan_id: UUID
    day: date
    recipe_id: UUID
    servings: int
    sides: tuple[DinnerSide, ...]
    status: str = ACTIVE


def _with_sides_of(proposed: PlanDayFields, before: PlanDayFields) -> PlanDayFields:
    """A day proposed again with the sides it had, when it still doesn't cook and eats from the same kind of source: a
    cooking day, or the freezer. They count only while it eats the same recipe (`Eating.picked`)."""
    same_source = (proposed.leftovers_servings is None) == (before.leftovers_servings is None)
    if proposed.dinner is not None or before.sides_recipe_id is None or not same_source:
        return proposed
    return replace(proposed, sides=before.sides, sides_recipe_id=before.sides_recipe_id)


def _uses(recipe: StoredRecipe, ingredients: Collection[UUID]) -> bool:
    """Whether a main recipe uses one of the ingredients (those that were bought and are left over, #80)."""
    return any(line.ingredient_id in ingredients for line in recipe.lines)


def _signature(claim: _Claim) -> str:
    """The dinner a day's deducted packs were taken for: its recipe, the servings it is cooked at and its sides, in
    an order of their own, so listing them otherwise on the recipe changes nothing. What isn't in it (the recipe's
    lines, a side's amount, an ingredient's mode) changes nothing a day holds. It is stored, so a dinner must keep the
    text it has: with no side or one side it is what it was before a dinner could have several (#337), and a side made
    at the dinner's servings is what it was before a side could be made for others (#340)."""
    return f"{claim.recipe_id}|{claim.servings}|{','.join(sorted(map(_side_token, claim.sides)))}"


def _side_token(side: DinnerSide) -> str:
    match side:
        case MadeSide(side=made, servings=servings):
            return f"{_side_token(made)}@{servings}"
        case IngredientSideFields(ingredient_id=ingredient_id):
            return f"i{ingredient_id}"
        case RecipeSideFields(recipe_id=recipe_id):
            return f"r{recipe_id}"


# A day that makes something, as `cooking_dinners` returns it.
CookingDinner = _Claim


def _event_eaters(
    days: Iterable[PlanDayFields], events: Sequence[StoredEvent], skip: Collection[date] = ()
) -> dict[date, int]:
    """The servings of the leftovers days of events eating from each cooking day, as `to_model` adds them. The eating
    days in `skip` are left out."""
    kinds: dict[date, dict[str, StoredEvent]] = defaultdict(dict)
    for event in events:
        kinds[event.day][event.kind] = event
    eaten: dict[date, int] = defaultdict(int)
    for day in days:
        leftovers = kinds[day.day].get("needLeftovers")
        if day.day in skip or "noDinner" in kinds[day.day] or leftovers is None or leftovers.source_day is None:
            continue
        if day.leftovers_servings is not None:
            eaten[leftovers.source_day] += day.leftovers_servings
    return eaten


def _claims_of(
    plan: StoredPlan,
    days: Iterable[PlanDayFields],
    events: Sequence[StoredEvent],
    eaten: Mapping[date, int],
    eating: Mapping[date, Eating],
    eaters: Mapping[date, Sequence[Eating]],
    today: date,
) -> list[_Claim]:
    """The days of a plan that take packs, from today on. A cooking day's dinner is at the servings its leftovers days
    (`eaten`, from every plan) and its extra that goes to the freezer add, and each of its sides at those it is made for
    (`eaters`: the leftovers days that eat from each day). A leftovers day or a freezer day (`eating`) takes them for
    the sides it makes itself."""
    kinds: dict[date, set[str]] = defaultdict(set)
    for event in events:
        kinds[event.day].add(event.kind)
    claims: list[_Claim] = []
    for day in days:
        if day.day < today:
            continue
        if (meal := eating.get(day.day)) is not None:
            if meal.recipe_id is not None:
                sides = tuple(MadeSide(side, meal.servings) for side in meal.made)
                claims.append(_Claim(plan.id, day.day, meal.recipe_id, 0, sides, status=plan.status))
        elif cooks(day, kinds[day.day]):
            servings = day.dinner.servings + eaten.get(day.day, 0) + (day.dinner.extra_freezer_servings or 0)
            made = side_servings_made(day.dinner, eaters.get(day.day, ()))
            sides = tuple(side if made[side] == servings else MadeSide(side, made[side]) for side in day.dinner.sides)
            claims.append(_Claim(plan.id, day.day, day.dinner.recipe_id, servings, sides, status=plan.status))
    return claims


def dinner_needs(
    recipes: Mapping[UUID, StoredRecipe],
    modes: Mapping[UUID, FreezerMode],
    recipe_id: UUID,
    servings: int,
    sides: Sequence[DinnerSide] = (),
    tolerance: int | None = None,
) -> list[Need]:
    """What a dinner needs of the ingredients in `modes` at `servings`: its recipe's lines and all its sides, scaled
    (`dinner_parts`), added per ingredient and rounded up to a whole base unit (`needs_of`). With the pack `tolerance`
    the needs say which packs are too big; a day that makes only sides is judged by the servings it makes them for. The
    need of the recipe's main protein, the one the API shows, is marked: only its pack can change the extra (#428)."""
    cooked = servings or max(made_for(sides, servings).values(), default=0) or 1
    recipe = recipes.get(recipe_id)
    protein = None if recipe is None else main_protein(recipe.main_protein_ingredient_id, recipe.protein_ingredient_ids)
    return needs_of(dinner_parts(recipes, recipe_id, servings, sides), modes, cooked, tolerance, protein)


@dataclass(frozen=True)
class _Freezer:
    """The freezer and what the recipes need from it. `modes` holds the freezer mode of each ingredient that can be
    frozen, `stock` the packs (all of them unclaimed), `recipes` every recipe, sides included."""

    modes: dict[UUID, FreezerMode]
    stock: Stock
    recipes: dict[UUID, StoredRecipe]
    # What the active plan's days have deducted (031-stash-deduction): the dinner the rows were taken for, and the
    # packs and amounts, by the day's plan and date.
    held: dict[tuple[UUID, date], tuple[str, list[tuple[UUID, int]]]] = field(default_factory=dict)
    # The household's pack tolerance in percent (None: no pack is too big), each freezable ingredient's thaw time, and
    # the time now: they decide when a day gives back a held pack that is too big for it (#411).
    tolerance: int | None = None
    thaw_days: dict[UUID, int | None] = field(default_factory=dict)
    now: datetime | None = None

    def needs(self, recipe_id: UUID, servings: int, sides: Sequence[DinnerSide] = ()) -> list[Need]:
        """What the dinner needs from the freezer at `servings`: its recipe's freezable lines, and its sides'."""
        return dinner_needs(self.recipes, self.modes, recipe_id, servings, sides, self.tolerance)

    def _given_back(self, claim: _Claim, held: Sequence[Taken]) -> set[UUID]:
        """The ingredients whose held packs are too big for the day's dinner and not taken out to thaw yet: the day
        gives them back (#411). What it holds of an ingredient the dinner no longer needs stays."""
        totals: dict[UUID, int] = {}
        for pack in held:
            totals[pack.ingredient_id] = totals.get(pack.ingredient_id, 0) + pack.amount
        return {
            need.ingredient_id
            for need in self.needs(claim.recipe_id, claim.servings, claim.sides)
            if need.mode == FreezerMode.WHOLE_PACK
            and need.too_big(totals.get(need.ingredient_id, 0))
            and self.now is not None
            and not thawing(claim.day, self.thaw_days.get(need.ingredient_id), self.now)
        }

    def assign(self, claims: Sequence[_Claim]) -> tuple[dict[tuple[UUID, date], list[Taken]], Stock]:
        """The packs each dinner takes, assigned for all of them at once, and the stock they leave. A day among
        `claims` that holds packs for the same dinner keeps them (`deducted`), so the others are assigned from what
        they leave, except those that are too big for it (`_given_back`). The packs held by a day that isn't among
        `claims` (a day a draft replaces, a dinner that changed) are back in the stock."""
        assigned, left, _ = self.resolve(claims)
        return assigned, left

    def resolve(
        self, claims: Sequence[_Claim]
    ) -> tuple[dict[tuple[UUID, date], list[Taken]], Stock, set[tuple[UUID, date]]]:
        """`assign`, and the days that keep all they hold. A day that gives only some of it back isn't among them: the
        rest of its packs are still `deducted`."""
        left = copy_of(self.stock)
        by_id = {pack.id: pack for pack in left}
        position = {pack.id: index for index, pack in enumerate(left)}
        wanted = {(claim.plan_id, claim.day): claim for claim in claims}
        fixed: dict[tuple[UUID, date], list[Taken]] = {}
        whole: set[tuple[UUID, date]] = set()
        for key, (signature, rows) in self.held.items():
            claim = wanted.get(key)
            if claim is None or _signature(claim) != signature:
                continue
            taken = []
            for pack_id, amount in rows:
                pack = by_id.get(pack_id)
                if pack is not None:
                    pack.left -= amount
                    taken.append(Taken(pack.id, pack.ingredient_id, pack.size, amount, deducted=True))
            if back := self._given_back(claim, taken):
                for pack in taken:
                    if pack.ingredient_id in back:
                        by_id[pack.pack_id].left += pack.amount
                taken = [pack for pack in taken if pack.ingredient_id not in back]
            elif taken:
                whole.add(key)
            if taken:
                fixed[key] = sorted(taken, key=lambda pack: position[pack.pack_id])
        # A day that holds packs but is short of an ingredient (no pack of it, or less than a loose one needs) is
        # topped up from what is left, before the days that hold nothing: only the shortfall, never another day's hold.
        topping: list[tuple[Hashable, Sequence[Need]]] = []
        for claim in claims:
            key = (claim.plan_id, claim.day)
            if key not in fixed:
                continue
            held: dict[UUID, int] = {}
            for pack in fixed[key]:
                held[pack.ingredient_id] = held.get(pack.ingredient_id, 0) + pack.amount
            short: list[Need] = []
            for need in self.needs(claim.recipe_id, claim.servings, claim.sides):
                have = held.get(need.ingredient_id, 0)
                if need.mode == FreezerMode.WHOLE_PACK:
                    # A day never takes a second pack next to the one it holds, so only a day with none of it is short.
                    if have == 0:
                        short.append(need)
                elif have < need.amount:
                    short.append(Need(need.ingredient_id, need.amount - have, need.mode))
            if short:
                topping.append((("top", *key), short))
        topped = assign(topping, left)
        for (_, *key), packs in topped.items():
            fixed[tuple(key)] = sorted([*fixed[tuple(key)], *packs], key=lambda pack: position[pack.pack_id])
        assigned = assign(
            [
                ((claim.plan_id, claim.day), self.needs(claim.recipe_id, claim.servings, claim.sides))
                for claim in claims
                if (claim.plan_id, claim.day) not in fixed
            ],
            left,
        )
        return {**fixed, **assigned}, left, whole


def _accept(refusal: Refusal | None) -> None:
    """422 for a change that is refused (app/services/by_hand.py)."""
    if refusal is not None:
        raise unprocessable(refusal.detail, code=refusal.code)


class PlanService:
    def __init__(
        self,
        plan_repo: PlanRepositoryProtocol,
        recipe_repo: RecipeRepositoryProtocol,
        settings_repo: SettingsRepositoryProtocol,
        ingredient_repo: IngredientRepositoryProtocol,
        freezer_pack_repo: FreezerPackRepositoryProtocol,
        event_repo: EventRepositoryProtocol,
        freezer_meal_repo: FreezerMealRepositoryProtocol,
        random: Random | None = None,
        *,
        calendar_sync: CalendarSyncTriggerProtocol | None = None,
        freshness: Freshness = Freshness(),
        shopping: ShoppingService | None = None,
    ) -> None:
        self._plans = plan_repo
        self._recipes = recipe_repo
        self._settings = settings_repo
        self._ingredients = ingredient_repo
        self._packs = freezer_pack_repo
        self._events = event_repo
        self._meals = freezer_meal_repo
        self._random = random or Random()
        self._freshness = freshness
        # Every change to the active plan's days wakes the calendar sync (#82), which writes their entries.
        self._calendar_sync = calendar_sync or NoCalendarSync()
        # The shopping lists are rebuilt at the end of every settle (`_hold`, #76).
        self._shopping_lists = shopping

    async def _fresh_ingredients(self, household_id: str) -> frozenset[UUID]:
        """The household's perishable ingredients, for the fresh-first ranking."""
        return frozenset(
            ingredient.id for ingredient in await self._ingredients.list_for_household(household_id) if ingredient.fresh
        )

    async def _shopping(self, household_id: str, first_day: date) -> Shopping:
        """The shopping days of a plan that starts on `first_day`, from the household's settings now."""
        settings = await self._settings.get(household_id) or DEFAULT_SETTINGS
        return Shopping.of_plan(
            first_day,
            await self._plans.today(),
            big_weekday=WEEKDAYS.index(settings.big_shopping_day),
            weekly_weekday=WEEKDAYS.index(settings.weekly_shopping_day),
        )

    async def current(self, household: Household) -> CurrentPlans:
        today = await self._plans.today()
        active = await self._plans.find_current(household.id, ACTIVE, today)
        draft = await self._plans.find_current(household.id, DRAFT, today)
        assigned = await self._assignment(household.id, today) if active or draft else {}
        return CurrentPlans(
            active=None if active is None else await self._model(household.id, active, assigned, today=today),
            draft=(
                None if draft is None else await self._model(household.id, draft, assigned, active=active, today=today)
            ),
        )

    async def suggest_length(self, household: Household) -> PlanLengthSuggestion:
        """How many dinners the protein in the freezer covers at the default servings, and a plan length from it."""
        settings = await self._settings.get(household.id) or DEFAULT_SETTINGS
        totals = await self._packs.protein_totals(household.id)
        if not totals:
            return PlanLengthSuggestion(days=None, freezerDinners=0)
        # What the active plan's dinners and the hand-added ones from today on claim doesn't count. The draft's
        # claims still do, since a new plan replaces it.
        today = await self._plans.today()
        freezer = await self._freezer(household.id)
        assigned, _ = freezer.assign(await self._claims(household.id, today, CONFIRMED_STATUSES))
        claimed = claimed_totals(assigned)
        totals = {
            ingredient_id: total - claimed.get(ingredient_id, 0)
            for ingredient_id, total in totals.items()
            if total > claimed.get(ingredient_id, 0)
        }
        if not totals:
            return PlanLengthSuggestion(days=None, freezerDinners=0)
        per_serving = amounts_per_serving(await self._recipes.list_for_household(household.id))
        dinners = freezer_dinners(totals, per_serving, servings=settings.default_servings)
        return PlanLengthSuggestion(days=suggested_days(dinners), freezerDinners=dinners)

    async def create(self, household: Household, body: PlanInput) -> Plan:
        """A draft with the planner's proposal for the period, replacing the household's draft."""
        today = await self._plans.today()
        _check_period(body.first_day, body.last_day, today)

        await self._plans.lock_plans(household.id)
        setup = await self._setup(household.id)
        events = await self._events.list_between(household.id, body.first_day, body.last_day)
        history = await self._history(household.id, body.first_day, setup)
        # The new draft replaces the old one and the active plan's days in its period, and when it doesn't keep later
        # dinners, the active plan's days after it: only the active plan's other days claim.
        keep = body.keep_later_dinners
        freezer = await self._freezer(household.id)
        keep_hand = body.keep_hand_added_dinners
        # The hand-added dinners in the period that are kept (#135) become days of the draft: their packs are taken,
        # and the other days are proposed around them. Those that are replaced take nothing.
        hand = await self._plans.find_current(household.id, HAND, today)
        copies = [
            replace(day, from_hand=True)
            for day in ([] if hand is None or not keep_hand else hand.days)
            if body.first_day <= day.day <= body.last_day
            and day.day >= today
            and day.dinner is not None
            and day.dinner.recipe_id is not None
        ]
        copied = {day.day for day in copies}
        others = [
            claim
            for claim in await self._claims(household.id, today, CONFIRMED_STATUSES)
            if (claim.day in copied and claim.status == HAND)
            or (
                not body.first_day <= claim.day <= body.last_day
                and (keep or claim.day < body.first_day or claim.status == HAND)
            )
        ]
        # The active plan's days after the period that are kept count for the gaps, as the days before it do (history).
        active = await self._plans.find_current(household.id, ACTIVE, today)
        later = [] if active is None or not keep else [day for day in active.days if day.day > body.last_day]
        # The hand-added days after the period are never deleted, so they count whatever `keep` says.
        later += await self._hand_days_after(household.id, body.last_day, today)
        day_rules = event_rules(
            [day for day in days_of(body.first_day, body.last_day) if day not in copied], setup.rules, events
        )
        proposed = propose(
            day_rules,
            setup.candidates,
            rules=setup.rules,
            history=history,
            servings=setup.servings,
            random=self._random,
            kept=await self._planned_days(household.id, [*later, *copies], setup),
            freezer=RunningStock(freezer.assign(others)[1], freezer.needs),
            shopping=await self._shopping(household.id, body.first_day),
            freshness=self._freshness,
            # The draft being replaced lets go of the meals its days reserve.
            ready=await self._ready_stock(household.id, today, replacing_draft=True),
            side_recipes=setup.side_times,
            feeders=await self._feeders(household.id, copies, events, setup, today),
        )
        days = pick_sides(
            sorted([*copies, *proposed], key=lambda day: day.day),
            setup.candidates,
            side_recipes=setup.side_recipes,
            random=self._random,
            only=[day.day for day in proposed] if copies else None,
            limits={rules.day: rules.side_minutes for rules in day_rules},
            side_times=setup.side_times,
        )
        plan = await self._plans.replace_draft(household.id, body.first_day, body.last_day, days, keep, keep_hand)
        if await self._sync_boxes(household.id):
            plan = await self._plans.get(household.id, plan.id) or plan
        return await self._model(household.id, plan)

    async def confirm(self, household: Household, plan_id: UUID) -> Plan:
        """Make the draft the household's active plan, or merge it into the active plan the household has (`merge`).

        Stash deduction (#20): the active plan's days hold their packs (`_hold`, at the end of `_sync_boxes`). A merge
        deletes the replaced and deleted days' rows (their packs are back), leaves the kept days' rows alone (nothing
        is deducted twice), and the draft's days take theirs.
        """
        today = await self._plans.today()
        await self._lock(household.id)
        plan = await self._confirmable(household.id, plan_id, today)
        active = await self._plans.find_current(household.id, ACTIVE, today)
        changed_days = changes_of(plan, active, await self._plans.get_hand(household.id), today)
        hand_dropped = changed_days.hand_dropped(keep_hand_added=plan.keep_hand_added_dinners)
        if active is None:
            plan = await self._plans.activate(
                household.id, plan_id, start=changed_days.start, hand_dropped=hand_dropped
            )
            changed = await self._hold(household.id)
        else:
            # Only the plans' rows change, under `lock_plans`: no recipe or side is written, so none needs locking.
            merged = merge(active, plan, changed_days)
            plan = await self._plans.merge_draft(
                household.id,
                active.id,
                plan.id,
                start=changed_days.start,
                dropped=changed_days.dropped(keep_later=plan.keep_later_dinners),
                hand_dropped=hand_dropped,
                gaps=merged.gaps,
                first_day=merged.first_day,
                last_day=merged.last_day,
            )
            # The dinners a merge replaces or deletes take their planned boxes with them.
            changed = await self._sync_boxes(household.id)
        if changed:
            plan = await self._plans.get(household.id, plan.id) or plan
        self._calendar_sync.wake(household.id)
        return await self._model(household.id, plan)

    async def delete(self, household: Household, plan_id: UUID) -> None:
        """Discard a draft. The active plan can't be discarded."""
        await self._plans.lock_plans(household.id)
        plan = await self._plans.get(household.id, plan_id)
        if plan is None:
            raise not_found(NOT_FOUND)
        if plan.status != DRAFT:
            raise conflict("Only a draft can be discarded, and this plan is active.", code=ProblemCode.PLAN_NOT_DRAFT)
        await self._plans.delete(household.id, plan_id)
        await self._sync_boxes(household.id)
        self._calendar_sync.wake(household.id)

    async def _confirmable(self, household_id: str, plan_id: UUID, today: date) -> StoredPlan:
        """The draft, or why it can't be confirmed: 404, 409 for a plan that is no draft, 422 when it has passed."""
        plan = await self._plans.get(household_id, plan_id)
        if plan is None:
            raise not_found(NOT_FOUND)
        if plan.status != DRAFT:
            raise conflict(
                "Only a draft can be confirmed, and this plan is already active.", code=ProblemCode.PLAN_NOT_DRAFT
            )
        if plan.last_day < today:
            raise unprocessable(f"The draft's last day ({plan.last_day.isoformat()}) has passed.")
        return plan

    async def start_changes(self, household: Household, first_day: date, last_day: date) -> StartPlanChanges:
        """What a plan for the period does to the planned days once it is confirmed (#435). It only reads, and locks
        nothing, as the two below."""
        today = await self._plans.today()
        _check_period(first_day, last_day, today)
        active = await self._plans.find_current(household.id, ACTIVE, today)
        hand = await self._plans.get_hand(household.id)
        return StartPlanChanges.model_validate(_changes_json(changes(first_day, last_day, active, hand, today)))

    async def confirm_changes(self, household: Household, plan_id: UUID) -> ConfirmPlanChanges:
        """What `confirm` would do to the planned days now, refused as it is."""
        today = await self._plans.today()
        draft = await self._confirmable(household.id, plan_id, today)
        active = await self._plans.find_current(household.id, ACTIVE, today)
        changed = changes_of(draft, active, await self._plans.get_hand(household.id), today)
        period = draft if active is None else merge(active, draft, changed)
        return ConfirmPlanChanges.model_validate(
            _changes_json(changed)
            | {"editedHandAddedDates": changed.edited, "firstDay": period.first_day, "lastDay": period.last_day}
        )

    async def clear_changes(self, household: Household) -> ClearPlansChanges:
        """What `clear` would remove now."""
        today = await self._plans.today()
        draft = await self._plans.find_current(household.id, DRAFT, today)
        active = await self._plans.find_current(household.id, ACTIVE, today)
        return ClearPlansChanges.model_validate(
            {"removedDates": cleared(active, today), "deletesDraft": draft is not None}
        )

    async def clear(self, household: Household) -> CurrentPlans:
        """Clear all planned dinners from today on (#138): the draft is deleted whole, the active plan loses its days
        from today on (it ends yesterday, or goes when it has no day before today). Days before today stay, and so
        do the hand-added days, which are no plan's. The removed days' packs are back through the same settle as
        every other plan write (`_sync_boxes` ends in `_hold`), all under `lock_plans`. Nothing to clear is not an
        error."""
        today = await self._plans.today()
        await self._plans.lock_plans(household.id)
        draft = await self._plans.find_current(household.id, DRAFT, today)
        active = await self._plans.find_current(household.id, ACTIVE, today)
        if draft is not None:
            await self._plans.delete(household.id, draft.id)
        if active is not None:
            await self._plans.clear_days(household.id, active.id, cleared(active, today))
        if draft is not None or active is not None:
            # The cleared days' planned boxes go, their packs are put back, and what has passed is left as it was.
            await self._sync_boxes(household.id)
            self._calendar_sync.wake(household.id)
        return CurrentPlans(active=None, draft=None)

    async def follow_events(self, household_id: str, dates: Collection[date], before: Sequence[StoredEvent]) -> None:
        """Bring these days in line with their events, which were `before` until now, in the household's draft and
        active plan and its hand-added days, from today on (#373). A day keeps what it eats, with its sides, its extra
        and its leftovers days, unless the events make another dinner necessary (`_kept_day`): only then is it proposed
        again (`repropose`). It doesn't matter who picked the dinner. Each plan's day is judged on its own. The caller
        holds `lock_plans`."""
        today = await self._plans.today()
        await self._repropose_hand(household_id, dates, None, today)
        targets = await self._touched(household_id, dates, today)
        if not targets:
            return
        # Locks the recipes before any day is written, as `repropose` does.
        setup = await self._setup(household_id)
        stored = await self._recipes.list_for_household(household_id)
        recipes = {recipe.id: _candidate(recipe, setup.families) for recipe in stored}
        hand = await self._plans.find_current(household_id, HAND, today)
        copied_from = {} if hand is None else {day.day: day for day in hand.days}
        again: list[tuple[StoredPlan, list[date]]] = []
        for plan, touched in targets:
            events = await self._events.list_between(household_id, plan.first_day, plan.last_day)
            eating = eating_days(plan.days, events)
            rules = zip(
                event_rules(touched, setup.rules, before), event_rules(touched, setup.rules, events), strict=True
            )
            days = {day.day: day for day in plan.days}
            changed: list[PlanDayFields] = []
            picked_again: list[date] = []
            for rules_before, rules_after in rules:
                day = days[rules_after.day]
                kept = await self._kept_day(
                    household_id,
                    replace(plan, days=tuple(days.values())),
                    day,
                    rules_before,
                    rules_after,
                    eating.get(day.day),
                    setup,
                    recipes,
                    today,
                )
                if kept is None:
                    picked_again.append(day.day)
                    continue
                copy = copied_from.get(day.day)
                if day.from_hand and copy is not None and copy.dinner is not None and kept.dinner is not None:
                    # A draft's untouched copy of a hand-added dinner stays what that dinner is (#135).
                    if copy.dinner.recipe_id == kept.dinner.recipe_id:
                        kept = replace(kept, dinner=copy.dinner)
                if kept != day:
                    changed.append(kept)
                    days[day.day] = kept
            await self._plans.save_days(household_id, plan.id, changed)
            if picked_again:
                again.append((replace(plan, days=tuple(days.values())), picked_again))
        if again:
            await self._propose_again(household_id, again, today)
        else:
            await self._sync_boxes(household_id)

    async def _kept_day(
        self,
        household_id: str,
        plan: StoredPlan,
        day: PlanDayFields,
        before: DayRules,
        after: DayRules,
        eating: Eating | None,
        setup: _Setup,
        recipes: Mapping[UUID, Candidate],
        today: date,
    ) -> PlanDayFields | None:
        """The day as it stays when its events change its rules from `before` to `after` (#373), or None when it has to
        be proposed again: an event decides the day or did until now, there is nothing to keep, or what it eats stops
        fitting (`keeps`). A day emptied by hand stays empty.

        More servings change only the amounts: a dinner gets exactly the day's servings, and neither its extra nor its
        pack is worked out again. A leftovers day gets them too, and its cooking day is then cooked that much bigger, as
        the plan is read. A day with ready-made meals gets boxes of the same recipe that cover them."""
        if after.kind != COOK:
            return None
        if day.emptied_by_hand:
            return day
        if before.kind != COOK:
            return None
        servings = (after.servings or setup.servings) if before.servings != after.servings else None
        cooks_it = day.dinner is not None
        if day.dinner is not None:
            recipe = None if day.dinner.recipe_id is None else recipes.get(day.dinner.recipe_id)
            sides = [DaySide(side) for side in day.dinner.sides]
        else:
            recipe = None if eating is None or eating.recipe_id is None else recipes.get(eating.recipe_id)
            sides = list(day.sides) if eating is not None and eating.picked else []
        if recipe is None:
            return None
        kept = keeps(
            recipe,
            sides,
            before,
            after,
            setup.side_times,
            cooked=cooks_it,
            leftovers=eating is not None and eating.cooking_day is not None,
        )
        if kept is None:
            return None
        if kept.options:
            picked = pick_varied(
                day.day,
                kept.sides,
                kept.options,
                [side.side for side in recipe.sides if not side.always],
                days=plan.days,
                candidates=recipes,
                side_ingredient_ids=setup.side_recipes,
                random=self._random,
                cooking_day=day.leftovers_of,
            )
            if day.dinner is not None:
                day = replace(day, dinner=replace(day.dinner, sides=tuple(side.side for side in picked)))
            else:
                day = replace(day, sides=picked)
        if servings is None:
            return day
        if day.dinner is not None:
            return replace(day, dinner=replace(day.dinner, servings=servings))
        if not day.meals:
            return replace(day, leftovers_servings=servings)
        total = sum(meal.servings for meal in day.meals)
        if total >= servings and all(total - meal.servings < servings for meal in day.meals):
            return day
        ready = await self._ready_stock(household_id, today, [(plan.id, day.day)])
        meals = ready.take(servings, {recipe.id})
        return None if meals is None else replace(day, meals=meals)

    async def _touched(
        self, household_id: str, dates: Collection[date], today: date, only_plan: UUID | None = None
    ) -> list[tuple[StoredPlan, list[date]]]:
        """The household's draft and active plan with those of the dates, from today on, that each has."""
        targets: list[tuple[StoredPlan, list[date]]] = []
        for status in (DRAFT, ACTIVE):
            plan = await self._plans.find_current(household_id, status, today)
            if plan is None or (only_plan is not None and plan.id != only_plan):
                continue
            touched = sorted({day for day in dates if day >= today and plan.first_day <= day <= plan.last_day})
            if touched:
                targets.append((plan, touched))
        return targets

    async def repropose(
        self,
        household_id: str,
        dates: Collection[date],
        *,
        only_plan: UUID | None = None,
        not_from: Collection[date] = (),
    ) -> None:
        """Propose these days again in the household's draft and active plan, where they are in the plan from today
        on, whatever they have: after an extra moved away from them, or their event lost its meals. A change to a
        day's events goes through `follow_events`, which keeps a dinner that can stay. Every other day keeps its
        dinner and its side. A day emptied by hand stays without a dinner of its own. The caller holds `lock_plans`.

        A day proposed again loses its extra: the leftovers day the planner made for it is proposed again too, and its
        planned box is dropped. A day that an event now takes leftovers from keeps its dinner but loses its extra, since
        the event decides that day. With `only_plan`, only that plan's days are proposed.

        A day without cooking (#343) can get the leftovers of a day that isn't proposed again (`_feeders`), which is
        then cooked bigger and loses the extra it had in the freezer; never of a day in `not_from`."""
        today = await self._plans.today()
        await self._repropose_hand(household_id, dates, only_plan, today)
        if targets := await self._touched(household_id, dates, today, only_plan):
            await self._propose_again(household_id, targets, today, not_from)

    async def _propose_again(
        self,
        household_id: str,
        targets: Sequence[tuple[StoredPlan, list[date]]],
        today: date,
        not_from: Collection[date] = (),
    ) -> None:
        """`repropose`, with each plan's own days. It ends in `_sync_boxes`."""
        # The recipes are locked FOR KEY SHARE before any day is written, as `create` does, so a recipe delete can't
        # deadlock with it.
        setup = await self._setup(household_id)
        draft = await self._plans.find_current(household_id, DRAFT, today)
        dropped: set[date] = set()
        for plan, touched in targets:
            events = await self._events.list_between(household_id, plan.first_day, plan.last_day)
            history = await self._history(household_id, plan.first_day, setup)
            # What an event's leftovers day takes from a day decides it: that day keeps no extra.
            sources = {
                event.source_day
                for event in events
                if event.kind == "needLeftovers" and event.source_day is not None and event.day in touched
            }
            released = [day for day in plan.days if day.day in sources and day.day not in touched]
            eaters = {
                day.day
                for day in plan.days
                if day.leftovers_of is not None and (day.leftovers_of in touched or day.leftovers_of in sources)
            }
            touched = sorted({*touched, *eaters})
            drops = {*touched, *sources}
            kept = [day for day in plan.days if day.day not in touched]
            freezer = await self._freezer(household_id)
            others = [
                claim
                for claim in await self._claims(household_id, today)
                if not (claim.plan_id == plan.id and claim.day in touched)
            ]
            emptied = {day.day for day in plan.days if day.day in touched and day.emptied_by_hand}
            # The gaps of a draft that keeps later dinners reach the active plan's days after it, as they do when it
            # is started.
            later = []
            if plan.status == DRAFT and plan.keep_later_dinners:
                active = await self._plans.find_current(household_id, ACTIVE, today)
                later = [] if active is None else [day for day in active.days if day.day > plan.last_day]
            later += await self._hand_days_after(household_id, plan.last_day, today)
            before = {day.day: day for day in plan.days}
            day_rules = [
                replace(rules, kind=NONE) if rules.day in emptied and rules.kind == COOK else rules
                for rules in event_rules(touched, setup.rules, events)
            ]
            wants_food = any(rules.wants_food for rules in day_rules)
            proposed = propose(
                day_rules,
                setup.candidates,
                rules=setup.rules,
                history=history,
                servings=setup.servings,
                random=self._random,
                shopping=await self._shopping(household_id, plan.first_day),
                freshness=self._freshness,
                kept=await self._planned_days(household_id, [*kept, *later], setup),
                freezer=RunningStock(freezer.assign(others)[1], freezer.needs),
                eaten=_event_eaters(plan.days, events, skip=touched),
                # The days proposed again let go of their meals; the kept days keep theirs.
                ready=await self._ready_stock(household_id, today, [(plan.id, day) for day in touched]),
                side_recipes=setup.side_times,
                feeders=await self._feeders(
                    household_id, [day for day in kept if day.day not in not_from], events, setup, today
                )
                if wants_food
                else (),
                had=before,
            )
            # The kept days that are now cooked bigger for a day without cooking: an extra can only go to one place.
            fed_from = {day.leftovers_of for day in proposed} - set(touched)
            fed_from = {day for day in fed_from if day is not None and before[day].dinner.extra_freezer_servings}
            released += [day for day in kept if day.day in fed_from]
            drops |= fed_from
            # Where both plans have a date its planned box is the draft's (`_sync_boxes`), so a change to the active
            # plan's day doesn't drop it.
            if plan.status == ACTIVE and draft is not None:
                drops = {day for day in drops if not draft.first_day <= day <= draft.last_day}
            dropped |= drops
            proposed = [
                _with_sides_of(replace(day, emptied_by_hand=True) if day.day in emptied else day, before[day.day])
                for day in proposed
            ]
            with_sides = pick_sides(
                sorted([*kept, *proposed], key=lambda day: day.day),
                setup.candidates,
                side_recipes=setup.side_recipes,
                random=self._random,
                only=touched,
                limits={rules.day: rules.side_minutes for rules in day_rules},
                side_times=setup.side_times,
            )
            with_sides = self._varied_without_cooking(
                plan, with_sides, [rules.day for rules in day_rules if rules.no_cooking], events, setup
            )
            rewritten = [
                replace(
                    day,
                    dinner=replace(day.dinner, extra_freezer_servings=None, sides_for_freezer=False),
                    from_hand=False,
                )
                for day in released
                if day.dinner is not None
            ]
            await self._plans.save_days(
                household_id, plan.id, [*rewritten, *[day for day in with_sides if day.day in touched]]
            )
        await self._sync_boxes(household_id, dropped=dropped)

    async def _feeders(
        self,
        household_id: str,
        days: Iterable[PlanDayFields],
        events: Sequence[StoredEvent],
        setup: _Setup,
        today: date,
    ) -> list[Feeder]:
        """The days among `days`, a plan's that keep their dinners, that can be cooked bigger for a day without cooking
        (#343): from today on, cooking a leftover friendly main, with no leftovers day of their own. An extra in the
        freezer doesn't stop a day, unless a day has reserved its planned box."""
        days = list(days)
        kinds: dict[date, set[str]] = defaultdict(set)
        for event in events:
            kinds[event.day].add(event.kind)
        eaten = {event.source_day for event in events} | {day.leftovers_of for day in days}
        recipes = {recipe.id: recipe for recipe in setup.candidates}
        feeders = []
        for day in days:
            if day.day < today or day.day in eaten or not cooks(day, kinds[day.day]):
                continue
            recipe = recipes.get(day.dinner.recipe_id)
            if recipe is None or not recipe.leftover_friendly:
                continue
            if day.dinner.extra_freezer_servings:
                box = await self._meals.planned_box(household_id, day.day)
                if box is not None and await self._meals.reserved_days(household_id, [box]):
                    continue
            feeders.append(Feeder(day.day, recipe, day.dinner.sides))
        return feeders

    def _varied_without_cooking(
        self,
        plan: StoredPlan,
        days: Sequence[PlanDayFields],
        no_cooking: Collection[date],
        events: Sequence[StoredEvent],
        setup: _Setup,
    ) -> list[PlanDayFields]:
        """The days, where a leftovers day or a freezer day in `no_cooking` that kept its sides (`_with_sides_of`) has
        its varied side picked again when it needs cooking and the recipe has one that doesn't (#343)."""
        recipes = {recipe.id: recipe for recipe in setup.candidates}
        changed = {day.day: day for day in days}
        for day in days:
            recipe = None if day.sides_recipe_id is None else recipes.get(day.sides_recipe_id)
            if day.day not in no_cooking or recipe is None:
                continue
            found = varied_without_cooking(recipe, day.sides, setup.side_times)
            if found is None:
                continue
            sides, options = found
            changed[day.day] = replace(
                day,
                sides=pick_varied(
                    day.day,
                    sides,
                    options,
                    [side.side for side in recipe.sides if not side.always],
                    days=list(changed.values()),
                    candidates=recipes,
                    side_ingredient_ids=setup.side_recipes,
                    random=self._random,
                    cooking_day=day.leftovers_of
                    or next((event.source_day for event in events if event.day == day.day and event.source_day), None),
                ),
            )
        return [changed[day.day] for day in days]

    async def _hand_days_after(self, household_id: str, day: date, today: date) -> list[PlanDayFields]:
        """The hand-added days after `day` (#135): they count for the gaps of a plan that ends on `day`, since no plan
        deletes them."""
        hand = await self._plans.find_current(household_id, HAND, today)
        return [] if hand is None else [other for other in hand.days if other.day > day]

    async def _repropose_hand(
        self, household_id: str, dates: Collection[date], only_plan: UUID | None, today: date
    ) -> None:
        """Bring the hand-added days on these dates, from today on, in line with their events (#135). An event that
        decides the day (no dinner, need leftovers) takes the dinner away, and the day with it, since a hand-added day
        exists only while it has a dinner. Otherwise the same recipe is placed again at the day's servings, keeping its
        sides. The caller holds `lock_plans`."""
        hand = await self._plans.find_current(household_id, HAND, today)
        if hand is None or (only_plan is not None and only_plan != hand.id):
            return
        touched = [day for day in hand.days if day.day in dates and day.day >= today]
        if not touched:
            return
        events = await self._events.list_between(household_id, touched[0].day, touched[-1].day)
        kinds: dict[date, set[str]] = defaultdict(set)
        for event in events:
            kinds[event.day].add(event.kind)
        settings = await self._settings.get(household_id) or DEFAULT_SETTINGS
        stored = await self._recipes.list_for_household(household_id)
        for planned in touched:
            dinner = planned.dinner
            if kinds[planned.day] & NOT_COOKING or dinner is None or dinner.recipe_id is None:
                await self._plans.delete_hand_day(household_id, planned.day)
                continue
            recipe = next((recipe for recipe in stored if recipe.id == dinner.recipe_id), None)
            if recipe is None or await self._recipes.get_locked(household_id, recipe.id, for_change=False) is None:
                await self._plans.delete_hand_day(household_id, planned.day)
                continue
            [day_rules] = event_rules([planned.day], _rules(settings), events)
            sides = self._sides_for(
                day_rules, recipe, dinner.sides, SideRecipes.of(stored), hand.days, stored, chosen=True
            )
            if sides is None:
                # The main needs cooking, and the day got a noCooking event (#343).
                await self._plans.delete_hand_day(household_id, planned.day)
                continue
            await self._place_day(
                Household(id=household_id, user_id=""),  # only its id is used
                self._hand_view(hand, planned.day),
                day_rules,
                settings,
                recipe,
                stored,
                keep_sides=sides,
            )

    def _sides_for(
        self,
        day_rules: DayRules,
        recipe: StoredRecipe,
        sides: Sequence[PreferredSideFields],
        side_recipes: SideRecipes,
        days: Sequence[PlanDayFields],
        recipes: Sequence[StoredRecipe],
        *,
        chosen: bool = False,
    ) -> tuple[PreferredSideFields, ...] | None:
        """The sides a dinner arrives with on a day: its own, also when one takes too long there (#361), but on a day
        without cooking (#343) another varied side when one doesn't need cooking. None when such a day can't have the
        dinner. `chosen` is a dinner the household put on the day before it got its event: only its main can rule it
        out, and a side that needs cooking stays, for `_broken` to flag."""
        if not day_rules.no_cooking:
            return tuple(sides)
        main = _candidate(recipe, {})
        kept = chosen and recipe.cooking_minutes == 0
        if not kept and not can_arrive(main, sides, side_recipes, no_cooking=True):
            return None
        found = varied_without_cooking(main, [DaySide(side) for side in sides], side_recipes)
        if found is None:
            return tuple(sides)
        others, options = found
        picked = pick_varied(
            day_rules.day,
            others,
            options,
            [side.side for side in recipe.sides if not side.always],
            days=days,
            candidates={other.id: _candidate(other, {}) for other in recipes},
            side_ingredient_ids={
                other.id: frozenset(line.ingredient_id for line in other.lines) for other in recipes if other.is_side
            },
            random=self._random,
        )
        return tuple(side.side for side in picked)

    @staticmethod
    def _hand_view(hand: StoredPlan | None, day: date) -> StoredPlan:
        """The hand-added plan as seen from one date: a plan of that single day, with its dinner if it has one. It
        keeps the real plan's id, so the day's own claims are found, and `NO_PLAN` when there is none yet."""
        planned = None if hand is None else next((other for other in hand.days if other.day == day), None)
        return StoredPlan(
            id=NO_PLAN if hand is None else hand.id,
            status=HAND,
            first_day=day,
            last_day=day,
            days=(planned or PlanDayFields(day=day, dinner=None),),
        )

    async def _model(
        self,
        household_id: str,
        plan: StoredPlan,
        assigned: Mapping[tuple[UUID, date], Sequence[Taken]] | None = None,
        *,
        active: StoredPlan | None | _Unread = _UNREAD,
        today: date | None = None,
    ) -> Plan:
        """The plan as the API shows it. `assigned` is the packs of every dinner (`_assignment`), and `active` the
        active plan (None for none), each worked out here when the caller has not, as `today` is."""
        today = today or await self._plans.today()
        events = await self._events.list_between(household_id, plan.first_day, plan.last_day)
        if assigned is None:
            assigned = await self._assignment(household_id, today)
        packs = {day: taken for (plan_id, day), taken in assigned.items() if plan_id == plan.id}
        eaters: list[Eating] = []
        if plan.status == HAND:
            eating = {}
            eaters = await self._eaters_of_hand(household_id, plan)
        else:
            others = await self._days_outside(household_id, plan, active)
            eating = eating_days(plan.days, events, others)
        recipes = {recipe.id: recipe for recipe in await self._recipes.list_for_household(household_id)}
        shown = replace(plan, status=ACTIVE) if plan.status == HAND else plan
        broken = await self._broken(household_id, plan, events, eating)
        return to_model(
            shown,
            events,
            broken,
            packs,
            eating=eating,
            eaters=eaters,
            recipes=recipes,
            today=None if plan.status == HAND else today,
        )

    async def _days_outside(
        self, household_id: str, plan: StoredPlan, active: StoredPlan | None | _Unread = _UNREAD
    ) -> list[PlanDayFields]:
        """`_outside_days`, with the hand-added days read here, the past ones too: today can eat what yesterday cooked.
        `active` is the active plan, when the caller has read it."""
        if plan.status == DRAFT and isinstance(active, _Unread):
            active = await self._plans.find_current(household_id, ACTIVE, await self._plans.today())
        hand = await self._plans.get_hand(household_id)
        return _outside_days(plan, None if isinstance(active, _Unread) else active, hand)

    async def _eaters_of_hand(self, household_id: str, hand: StoredPlan) -> list[Eating]:
        """The confirmed plans' leftovers days that eat from the hand-added days `hand`, which are cooked bigger for
        them."""
        until = hand.last_day + timedelta(days=FRIDGE_DAYS)
        eaters: list[Eating] = []
        for plan in await self._plans.planned_days_between(household_id, hand.first_day, until):
            if plan.status != HAND:
                events = await self._events.list_between(household_id, plan.first_day, plan.last_day)
                eating = eating_days(plan.days, events, _outside_days(plan, None, hand))
                eaters += [meal for meal in eating.values() if meal.cooking_day in hand.days]
        return eaters

    async def _ready_stock(
        self,
        household_id: str,
        today: date,
        released: Collection[tuple[UUID, date]] = (),
        avoid: Collection[UUID] = (),
        *,
        replacing_draft: bool = False,
    ) -> ReadyStock:
        """The ready-made meals the planner may give a day (#239), locked FOR SHARE so none changes or goes before it
        is reserved. The plan days in `released` are written again by the caller, so their meals are free, and so are
        the meals of every draft day when `replacing_draft`; the meals in `avoid` are left out. The caller holds
        `lock_plans`."""
        boxes = await self._meals.available(household_id, today, released, replacing_draft=replacing_draft)
        return ReadyStock(boxes, avoid=avoid)

    async def _freezer(
        self,
        household_id: str,
        packs: Sequence[StoredFreezerPack] | None = None,
        deductions: Sequence[StoredDeduction] | None = None,
    ) -> _Freezer:
        """The freezer's packs, what the active plan's days hold of them and what the recipes need from it. Without
        packs nothing else is read. A caller that has locked the packs passes them (and the rows) in."""
        if packs is None:
            packs = await self._packs.list_for_household(household_id)
        if not packs:
            return _Freezer(modes={}, stock=[], recipes={})
        if deductions is None:
            deductions = await self._packs.deductions(household_id)
        held: dict[tuple[UUID, date], tuple[str, list[tuple[UUID, int]]]] = {}
        for row in deductions:
            held.setdefault((row.plan_id, row.day), (row.signature, []))[1].append((row.pack_id, row.amount))
        frozen = [
            ingredient
            for ingredient in await self._ingredients.list_for_household(household_id)
            if ingredient.can_be_frozen and ingredient.freezer_mode is not None
        ]
        settings = await self._settings.get(household_id) or DEFAULT_SETTINGS
        return _Freezer(
            modes={ingredient.id: ingredient.freezer_mode for ingredient in frozen},
            stock=stock_of(packs),
            recipes={recipe.id: recipe for recipe in await self._recipes.list_for_household(household_id)},
            held=held,
            tolerance=settings.pack_tolerance_percent,
            thaw_days={ingredient.id: ingredient.thaw_days_ahead for ingredient in frozen},
            now=await self._plans.now() if held else None,
        )

    async def _claims(
        self, household_id: str, today: date, statuses: Sequence[str] = PLAN_STATUSES, *, since: date | None = None
    ) -> list[_Claim]:
        """The dinners that claim packs, in date order: the cooking days from today on of the draft, the active plan
        and the hand-added days. Where the draft shares a date with the active plan only the draft's day claims, since
        confirming it replaces the active plan's; and the active plan's days after the draft stop claiming when the
        draft deletes them (`keep_later_dinners`). A hand-added day is replaced only inside the draft's period, and
        never by `keep_later_dinners`. A leftovers day adds its servings to its cooking day in either plan, and to the
        sides it eats as leftovers, and like a freezer day it claims for the sides it makes itself. With `since`, the
        days from then on, for what the passed days needed."""
        plans: list[tuple[StoredPlan, list[PlanDayFields]]] = []
        replaced: list[tuple[date, date]] = []
        replaced_hand: list[tuple[date, date]] = []
        for status in statuses:
            # The past hand-added days claim nothing, but today can eat what yesterday cooked.
            plan = (
                await self._plans.get_hand(household_id)
                if status == HAND
                else await self._plans.find_current(household_id, status, today)
            )
            if plan is None:
                continue
            shadows = replaced_hand if status == HAND else replaced
            days = [day for day in plan.days if not any(first <= day.day <= last for first, last in shadows)]
            plans.append((plan, days))
            if status == DRAFT:
                replaced.append((plan.first_day, plan.last_day if plan.keep_later_dinners else date.max))
                replaced_hand.append((plan.first_day, plan.last_day))
        if not plans:
            return []
        events = await self._events.list_between(
            household_id, min(plan.first_day for plan, _ in plans), max(plan.last_day for plan, _ in plans)
        )
        eaten = _event_eaters([day for _, days in plans for day in days], events)
        for _, days in plans:
            for source, eating in planner_eaters(days, events).items():
                eaten[source] += sum(day.leftovers_servings for day in eating)
        # What each day that doesn't cook eats: from a day of its own plan first, and otherwise of any other. These are
        # the days of `_outside_days`, but where a draft's day replaces a hand-added one it is the draft's.
        every_day = [day for _, days in plans for day in days]
        eating = [
            {day: meal for day, meal in eating_days(plan.days, events, every_day).items() if meal.day in days}
            for plan, days in plans
        ]
        # A day of the active plan that a draft's day replaces is cooked by neither, so days are matched themselves.
        eaters: list[dict[date, list[Eating]]] = [
            {
                day.day: [meal for meals in eating for meal in meals.values() if meal.cooking_day is day]
                for day in days
                if day.dinner is not None
            }
            for _, days in plans
        ]
        claims = [
            claim
            for (plan, days), meals, eating_from in zip(plans, eating, eaters, strict=True)
            for claim in _claims_of(plan, days, events, eaten, meals, eating_from, since or today)
        ]
        return sorted(claims, key=lambda claim: claim.day)

    async def cooking_dinners(self, household_id: str, today: date) -> list[CookingDinner]:
        """The active plan's dinners and the hand-added dinners from `today` on that cook a recipe of their own, in date
        order, at the servings they are cooked at (their own plus their leftovers days'), and the leftovers days and
        freezer days, at 0 servings and with the sides they make themselves. The draft's days are not included. Thaw
        reminders (app/services/thaw_reminders.py) are worked out from these."""
        return await self._claims(household_id, today, CONFIRMED_STATUSES)

    async def _assignment(self, household_id: str, today: date) -> dict[tuple[UUID, date], list[Taken]]:
        """The packs every dinner of the draft and the active plan takes, assigned for all of them at once."""
        freezer = await self._freezer(household_id)
        if not freezer.stock:
            return {}
        return freezer.assign(await self._claims(household_id, today))[0]

    async def _stock_left(
        self, household_id: str, today: date, freezer: _Freezer, *, without: tuple[UUID, date]
    ) -> Stock:
        """The stock no other day has claimed: what the dinners of the draft and the active plan leave, the dinner on
        `without` (a plan and a day) giving its packs back."""
        claims = [claim for claim in await self._claims(household_id, today) if (claim.plan_id, claim.day) != without]
        return freezer.assign(claims)[1]

    async def _broken(
        self, household_id: str, plan: StoredPlan, events: Sequence[StoredEvent], eating: Mapping[date, Eating]
    ) -> dict[date, tuple[CandidateReason, ...]]:
        """The rules each day that cooks its own recipe breaks, worked out from the plan as it stands, the same way
        as `candidates` checks a recipe on a day: the settings and the day's events now, each recipe's main protein
        and family now, and the gaps both ways to the plan's other cooking days and the active plans' days outside
        its period. For the time rule the sides the day has count, not those the recipe would bring (#361). A dinner
        whose recipe is gone breaks nothing. A leftovers day or a freezer day (`eating`) breaks only the time rule, with
        a side it makes itself. A day without cooking has the rule for that instead of the time rule, which names every
        side (#343)."""
        cooking = [day for day in plan.days if day.dinner is not None and day.dinner.recipe_id is not None]
        making = {day: meal.made for day, meal in eating.items() if meal.made}
        if not cooking and not making:
            return {}
        rules = _rules(await self._settings.get(household_id) or DEFAULT_SETTINGS)
        families = await self._ingredients.protein_families(household_id)
        stored = await self._recipes.list_for_household(household_id)
        by_id = {recipe.id: _candidate(recipe, families) for recipe in stored}
        side_recipes = SideRecipes.of(stored)
        reach = timedelta(days=rules.longest_gap)
        around = await self._plans.cooking_days_around(
            household_id, plan, plan.first_day - reach, plan.last_day + reach
        )
        planned = [_planned_as(other, recipe_id, by_id.get(recipe_id)) for other, recipe_id in around]
        day_rules = {rule.day: rule for rule in event_rules([day.day for day in cooking], rules, events)}
        broken: dict[date, tuple[CandidateReason, ...]] = {}
        recipes = {recipe.id: recipe for recipe in stored}

        def shown(recipe_id: UUID | None, sides: Sequence[PreferredSideFields]) -> list[PreferredSideFields]:
            return [side.side for side in served(recipes[recipe_id], sides)] if recipe_id in recipes else []

        for day in cooking:
            recipe = by_id.get(day.dinner.recipe_id) if day.dinner and day.dinner.recipe_id else None
            rule = day_rules[day.day]
            if recipe is not None and rule.kind == COOK:
                made = shown(recipe.id, day.dinner.sides)
                broken[day.day] = broken_rules(
                    recipe, rule, rules, nearby_of(day.day, planned), side_recipes, made=made
                )
                if rule.no_cooking:
                    broken[day.day] = (
                        *broken_by_cooking(made, side_recipes, recipe.cooking_minutes),
                        *broken[day.day],
                    )
        for rule in event_rules(list(making), rules, events):
            if rule.no_cooking:
                broken[rule.day] = broken_by_cooking(shown(eating[rule.day].recipe_id, making[rule.day]), side_recipes)
            else:
                broken[rule.day] = broken_by_sides(making[rule.day], rule, side_recipes)
        return broken

    async def _setup(self, household_id: str) -> _Setup:
        """What the planner needs from the household. The mains and side recipes are locked FOR KEY SHARE."""
        settings = await self._settings.get(household_id) or DEFAULT_SETTINGS
        families = await self._ingredients.protein_families(household_id)
        fresh = await self._fresh_ingredients(household_id)
        mains = await self._recipes.list_for_planning(household_id)
        sides = await self._recipes.list_sides_for_planning(household_id)
        return _Setup(
            rules=_rules(settings),
            servings=settings.default_servings,
            families=families,
            candidates=[_candidate(recipe, families, fresh) for recipe in mains],
            side_recipes={recipe.id: frozenset(line.ingredient_id for line in recipe.lines) for recipe in sides},
            side_times=SideRecipes.of(sides),
        )

    async def _history(self, household_id: str, first_day: date, setup: _Setup) -> History:
        """What the active plans have planned before the period, as far back as the longest gap reaches. A recipe's
        main protein and family are worked out as they are now, like the candidates'."""
        last_planned = await self._plans.last_planned(
            household_id, since=first_day - timedelta(days=setup.rules.longest_gap), before=first_day
        )
        history = History()
        for recipe_id, day in last_planned.items():
            planned = await self._planned(household_id, recipe_id, day, setup)
            history.add(day, recipe_id, planned.protein_id, planned.family_id)
        return history

    async def _planned_days(self, household_id: str, days: Iterable[PlanDayFields], setup: _Setup) -> list[Planned]:
        """The days that cook a recipe, as the planner's `kept` days."""
        return [
            await self._planned(household_id, day.dinner.recipe_id, day.day, setup)
            for day in days
            if day.dinner is not None and day.dinner.recipe_id is not None
        ]

    async def _planned(self, household_id: str, recipe_id: UUID, day: date, setup: _Setup) -> Planned:
        """A planned recipe with its main protein and family as they are now."""
        recipe = next((candidate for candidate in setup.candidates if candidate.id == recipe_id), None)
        if recipe is None:
            # Planned as a main, and a side since: its protein still counts.
            stored = await self._recipes.get(household_id, recipe_id)
            recipe = None if stored is None else _candidate(stored, setup.families)
        if recipe is None:
            return Planned(day=day, recipe_id=recipe_id)
        return Planned(day=day, recipe_id=recipe_id, protein_id=recipe.protein_id, family_id=recipe.family_id)

    async def set_sides(self, household: Household, plan_id: UUID, day: date, body: PlanDaySidesInput) -> Plan:
        """Replace a day's sides with those of the body: any of its recipe's sides, and at most one varied one. Varied
        sides the day already has may all stay, since a recipe edit can leave a day with several. On a leftovers day or
        a freezer day they are sides of the recipe it eats, and each keeps being leftovers or made that day unless the
        body says which."""

        sent = [SideChoice(_side_fields(side), side.leftovers) for side in body.sides]

        def chosen(recipe: StoredRecipe, current: Sequence[PreferredSideFields]) -> list[PreferredSideFields]:
            _accept(sides_refusal(day, recipe, sent, current))
            return [choice.side for choice in sent]

        def on_eating(recipe: StoredRecipe, eating: Eating, side_recipes: SideRecipes) -> list[DaySide]:
            has = {side.side: side.leftovers for side in eating.sides}
            _accept(sides_refusal(day, recipe, sent, has, eating.cooked))
            sides: list[DaySide] = []
            for choice in sent:
                leftovers = choice.leftovers
                if leftovers is None:
                    leftovers = has.get(choice.side, starts_as_leftovers(choice.side, eating.cooked, side_recipes))
                sides.append(DaySide(choice.side, leftovers))
            # A side eaten as leftovers that the cooking day doesn't have now isn't shown, so the body can't name it. It
            # stays, to come back with the cooking day's, unless the body gives the day another varied side.
            always = {side.side for side in recipe.sides if side.always}
            sent_sides = {side.side for side in sides}
            if eating.picked:
                sides += [
                    side
                    for side in eating.day.sides
                    if side.side not in has
                    and side.side not in sent_sides
                    and (side.side in always or sent_sides <= always)
                ]
            return sides

        return await self._change_sides(household, plan_id, day, chosen, on_eating)

    async def _change_sides(
        self,
        household: Household,
        plan_id: UUID,
        day: date,
        chosen: Callable[[StoredRecipe, Sequence[PreferredSideFields]], list[PreferredSideFields]],
        on_eating: Callable[[StoredRecipe, Eating, SideRecipes], list[DaySide]],
    ) -> Plan:
        """Give a day the sides `chosen` answers, from its recipe and the sides it has now. For a leftovers day or a
        freezer day `on_eating` answers them, from the recipe it eats.

        On the draft and the active plan, on a day from today on with a dinner. Locks, in this order: the household's
        plans, the dinner's recipe FOR SHARE (so its sides can't change and it can't be deleted), then each side's
        ingredient or side recipe FOR SHARE (so it can't be deleted or made a main), before the plan day is written.
        Referenced rows before the referencing one, as a delete's foreign key check takes them.
        """
        today = await self._plans.today()
        await self._lock(household.id)
        plan, planned = await self._plan_day(household, plan_id, day)
        _accept(past_day_refusal(day, today))
        events = await self._events.list_between(household.id, plan.first_day, plan.last_day)
        eating = eating_days(plan.days, events, await self._days_outside(household.id, plan)).get(day)
        if eating is not None:
            return await self._change_eating_sides(household, plan, eating, on_eating)
        dinner = planned.dinner
        if any(event.day == day and event.kind in NOT_COOKING for event in events):
            raise unprocessable(NO_DINNER.format(day=day.isoformat()))
        if dinner is None or dinner.recipe_id is None:
            raise unprocessable(NO_DINNER.format(day=day.isoformat()))
        # A recipe deleted since the plan was read has emptied the day (RecipeService.delete), and the recipe can't be
        # deleted once it is locked here.
        if await self._recipes.get_locked(household.id, dinner.recipe_id, for_change=False) is None:
            raise unprocessable(NO_DINNER.format(day=day.isoformat()))
        recipe = await self._recipes.get(household.id, dinner.recipe_id)
        if recipe is None:
            raise unprocessable(NO_DINNER.format(day=day.isoformat()))
        # The sides as the recipe has them now that it is locked.
        current = [side.side for side in served(recipe, dinner.sides)]
        sides = chosen(recipe, current)
        if set(sides) != set(current):
            if await self._sides_locked(household, sides) != tuple(sides):
                raise unprocessable(NOT_A_SIDE.format(recipe=recipe.name))
            await self._plans.set_sides(household.id, plan_id, day, sides)
            await self._hold(household.id)
            self._calendar_sync.wake(household.id)
        return await self._saved(household, plan_id)

    async def _change_eating_sides(
        self,
        household: Household,
        plan: StoredPlan,
        eating: Eating,
        chosen: Callable[[StoredRecipe, Eating, SideRecipes], list[DaySide]],
    ) -> Plan:
        """`_change_sides` for a leftovers day or a freezer day, with the recipe it eats locked the same way."""
        day = eating.day.day
        recipe = None
        if (
            eating.recipe_id is not None
            and await self._recipes.get_locked(household.id, eating.recipe_id, for_change=False) is not None
        ):
            recipe = await self._recipes.get(household.id, eating.recipe_id)
        if recipe is None:
            raise unprocessable(NO_DINNER.format(day=day.isoformat()))
        side_recipes = SideRecipes.of(await self._recipes.list_for_household(household.id))
        sides = chosen(recipe, eating, side_recipes)
        if not eating.picked or set(sides) != set(eating.day.sides):
            wanted = tuple(side.side for side in sides)
            if await self._sides_locked(household, wanted) != wanted:
                raise unprocessable(NOT_A_SIDE.format(recipe=recipe.name))
            await self._plans.set_day_sides(household.id, plan.id, day, recipe.id, sides)
            await self._hold(household.id)
            self._calendar_sync.wake(household.id)
        return await self._saved(household, plan.id)

    async def _lock(self, household_id: str) -> None:
        """`lock_plans`, and the household's side recipes FOR KEY SHARE, for a change to what the days eat: the sides of
        the days that eat leftovers are picked after the days are written (`_sync_day_sides`), and a side recipe that is
        being deleted then would wait for those days."""
        await self._plans.lock_plans(household_id)
        await self._recipes.list_sides_for_planning(household_id)

    async def _sides_locked(
        self, household: Household, sides: Sequence[PreferredSideFields]
    ) -> tuple[PreferredSideFields, ...]:
        """Lock each side's ingredient or side recipe FOR SHARE, and answer those the household still has."""
        return tuple([side for side in sides if await self._side_locked(household, side)])

    async def _side_locked(self, household: Household, side: PreferredSideFields) -> bool:
        """Lock the side's ingredient or side recipe FOR SHARE. False when the household has none with that id."""
        match side:
            case IngredientSideFields(ingredient_id=ingredient_id):
                locked = await self._ingredients.get_locked(household.id, ingredient_id, for_change=False)
            case RecipeSideFields(recipe_id=recipe_id):
                locked = await self._recipes.get_locked(household.id, recipe_id, for_change=False)
        return locked is not None

    async def candidates(
        self, household: Household, plan_id: UUID, day: date, protein: str | None
    ) -> list[SlotCandidate]:
        """Every main with the rules it would break on the day, fewest first, then the ones the day's freshness
        preference favours (`Freshness`), then by name A–Ö.

        The day's rules come from the settings and its events, as the planner's do, and the gaps count the cooking
        days on both sides (`cooking_days_around`), not the day itself. Then better freezer coverage comes first: from
        the stock the plan's other days leave, at the day's servings and its leftovers days'. `protein` keeps the
        mains with that main protein (an ingredient's id), those without one (`none`), or those whose main protein
        has an unclaimed pack in that stock (`unclaimed`). It only reads, and locks nothing.
        """
        plan, _ = await self._plan_day(household, plan_id, day)
        return await self._candidates(household, plan, day, protein)

    async def day_candidates(self, household: Household, day: date, protein: str | None) -> list[SlotCandidate]:
        """`candidates` for a date with no plan id (#135): a date inside the active plan's span is ranked as the plan
        ranks it, any other as a hand-added day would be, against the planned days around it. It only reads."""
        plan, _ = await self._day_target(household.id, day, await self._plans.today())
        return await self._candidates(household, plan, day, protein)

    async def _candidates(
        self, household: Household, plan: StoredPlan, day: date, protein: str | None
    ) -> list[SlotCandidate]:
        wanted = _protein_filter(protein)
        settings = await self._settings.get(household.id) or DEFAULT_SETTINGS
        rules = _rules(settings)
        families = await self._ingredients.protein_families(household.id)
        fresh = await self._fresh_ingredients(household.id)
        # Sorted by name A–Ö, and the ranking keeps that order among recipes equal on every key.
        stored = await self._recipes.list_for_household(household.id)
        by_id = {recipe.id: _candidate(recipe, families, fresh) for recipe in stored}
        mains = [by_id[recipe.id] for recipe in stored if not recipe.is_side]
        today = await self._plans.today()
        freezer = await self._freezer(household.id)
        left = await self._stock_left(household.id, today, freezer, without=(plan.id, day))
        if wanted is not None and wanted.unclaimed:
            mains = [recipe for recipe in mains if has_unclaimed(left, recipe.protein_id)]
        elif wanted is not None:
            mains = [recipe for recipe in mains if recipe.protein_id == wanted.protein_id]
        events = await self._events.list_between(household.id, plan.first_day, plan.last_day)
        [day_rules] = event_rules([day], rules, events)
        side_recipes = SideRecipes.of(stored)
        # The one rule that leaves recipes out: a day without cooking lists only what it can have (#343).
        mains = [recipe for recipe in mains if can_have(recipe, day_rules, side_recipes)]
        reach = timedelta(days=rules.longest_gap)
        cooking = await self._plans.cooking_days_around(household.id, plan, day - reach, day + reach)
        # A recipe planned as a main, and a side since, still counts with its protein.
        nearby = nearby_of(day, (_planned_as(other, recipe_id, by_id.get(recipe_id)) for other, recipe_id in cooking))
        stored_by_id = {recipe.id: recipe for recipe in stored}
        free = self._free_days(plan, events, day, today, rules)
        shopping = await self._shopping(household.id, plan.first_day)
        unused = await self._unused(household.id)
        ranked = []
        for recipe, broken in rank(mains, day_rules, rules=rules, nearby=nearby, side_recipes=side_recipes):
            # At the servings the dinner would get: its own, the leftovers days of events' and its extra, once that has
            # followed the pack.
            settled = self._settled(
                stored_by_id[recipe.id], day_rules, plan, events, settings, free, freezer, left, side_recipes
            )
            coverage, taken = coverage_of(freezer.needs(recipe.id, settled.total), left)
            ranked.append((recipe, broken, coverage, taken))
        # Fewest broken rules, then better coverage, then the recipes that use goods that were bought and are left over
        # (#80), then the recipes the day's freshness preference favours; the sort is stable, so A–Ö is kept among
        # equals.
        ranked.sort(
            key=lambda candidate: (
                len(candidate[1]),
                COVERAGE_RANK[candidate[2]],
                not _uses(stored_by_id[candidate[0].id], unused),
                self._freshness.tier(candidate[0], day, shopping),
            )
        )
        return [
            SlotCandidate.model_validate(
                {
                    "recipeId": recipe.id,
                    "brokenRules": [_candidate_rule(reason) for reason in broken],
                    "coverage": coverage,
                    "packs": [
                        {
                            "packId": pack.pack_id,
                            "ingredientId": pack.ingredient_id,
                            "size": pack.size,
                            "deducted": False,  # a candidate's packs are never held: the day gives its own back
                            "amount": pack.amount,
                        }
                        for pack in taken
                    ],
                }
            )
            for recipe, broken, coverage, taken in ranked
        ]

    async def set_dinner(self, household: Household, plan_id: UUID, day: date, body: PlanDayDinnerInput) -> Plan:
        """Place a main on a day from today on, in the draft or the active plan, whatever rules it breaks.

        The dinner gets the day's own servings (its more-servings event's, or the default) and a new side, and the
        day loses its No suitable option flag. A leftovers day eating from it follows, as the plan is read. Placing
        the recipe the day already has changes nothing. Locks, in this order, as `set_sides` takes them: the
        household's plans, the recipe FOR SHARE (so it can't be deleted, made a side or lose its sides), then the
        picked side's ingredient or side recipe FOR SHARE, before the plan day is written.
        """
        today = await self._plans.today()
        await self._lock(household.id)
        plan, planned = await self._plan_day(household, plan_id, day)
        await self._put_dinner(household, plan, planned, day, today, body)
        return await self._saved(household, plan.id)

    async def set_day_dinner(self, household: Household, day: date, body: PlanDayDinnerInput) -> PlanDay:
        """`set_dinner` for a date with no plan id (#135). A date inside the active plan's span is a day of that plan;
        any other date gets a hand-added dinner, with no extra. The locks are `set_dinner`'s."""
        today = await self._plans.today()
        await self._lock(household.id)
        if day < today:
            raise unprocessable(PAST_DAY.format(day=day.isoformat(), today=today.isoformat()))
        plan, planned = await self._day_target(household.id, day, today)
        await self._put_dinner(household, plan, planned, day, today, body)
        return await self._day_model(household.id, day, today)

    async def _put_dinner(
        self,
        household: Household,
        plan: StoredPlan,
        planned: PlanDayFields,
        day: date,
        today: date,
        body: PlanDayDinnerInput,
    ) -> None:
        """Place the recipe of `body` on a day of `plan` (a plan's own, or a hand-added day as `_day_target` gives it).
        The caller holds `lock_plans`."""
        if day < today:
            raise unprocessable(PAST_DAY.format(day=day.isoformat(), today=today.isoformat()))
        events = await self._events.list_between(household.id, day, day)
        if any(event.kind in NOT_COOKING for event in events):
            raise unprocessable(NOT_COOKING_DAY.format(day=day.isoformat()))
        locked = await self._recipes.get_locked(household.id, body.recipe_id, for_change=False)
        if locked is None or locked.is_side:
            raise unprocessable(NOT_A_MAIN)
        if planned.dinner is not None and planned.dinner.recipe_id == body.recipe_id:
            return
        settings = await self._settings.get(household.id) or DEFAULT_SETTINGS
        [day_rules] = event_rules([day], _rules(settings), events)
        stored = await self._recipes.list_for_household(household.id)
        recipe = next((recipe for recipe in stored if recipe.id == body.recipe_id), None)
        if recipe is None:
            raise AssertionError("The recipe is gone, although it was locked.")
        if not can_have(_candidate(recipe, {}), day_rules, SideRecipes.of(stored)):
            _accept(needs_cooking_refusal(recipe.name, recipe.cooking_minutes, day))
        await self._place_day(household, plan, day_rules, settings, recipe, stored)

    async def _place(
        self,
        household: Household,
        plan: StoredPlan,
        day_rules: DayRules,
        settings: StoredSettings,
        recipe: StoredRecipe,
        recipes: Sequence[StoredRecipe],
    ) -> Plan:
        """`_place_day`, answering the saved plan."""
        await self._place_day(household, plan, day_rules, settings, recipe, recipes)
        return await self._saved(household, plan.id)

    async def _place_day(
        self,
        household: Household,
        plan: StoredPlan,
        day_rules: DayRules,
        settings: StoredSettings,
        recipe: StoredRecipe,
        recipes: Sequence[StoredRecipe],
        *,
        keep_sides: Sequence[PreferredSideFields] | None = None,
    ) -> None:
        """Put a locked main on a day, at the day's own servings (its more-servings event's, or the default) and with
        new sides, clearing the day's flag and its emptied-by-hand mark. The dinner gets a fresh proposal for its
        extra, which follows the pack (`settle`); the extra of the dinner the day had is gone, so a leftovers
        day it fed is proposed again, unless the new extra reuses it, and its planned box is dropped. The caller holds
        `lock_plans`.

        On a hand-added day (`plan` is its single-day view, `_hand_view`) there is no extra, and the day is saved in the
        household's hand-added plan, which is made with its first day. `keep_sides` keeps those sides, rather
        than picking new ones, for a day placed again."""
        day = day_rules.day
        today = await self._plans.today()
        events = await self._events.list_between(household.id, plan.first_day, plan.last_day)
        freezer = await self._freezer(household.id)
        left = await self._stock_left(household.id, today, freezer, without=(plan.id, day))
        free = self._free_days(plan, events, day, today, _rules(settings))
        result = self._settled(recipe, day_rules, plan, events, settings, free, freezer, left, SideRecipes.of(recipes))
        dinner = PlanDinnerFields(
            recipe_id=recipe.id,
            recipe_name=recipe.name,
            servings=result.own,
            extra_freezer_servings=result.extra.servings if result.extra.use == FREEZER else None,
        )
        if keep_sides is not None:
            # The sides are locked FOR SHARE as `set_sides` locks them, and the day goes without one that is gone.
            kept = await self._sides_locked(household, keep_sides)
            placed = PlanDayFields(day=day, dinner=replace(dinner, sides=kept))
        else:
            placed = await self._with_new_sides(
                household,
                plan,
                PlanDayFields(day=day, dinner=dinner),
                recipes,
                await self._ingredients.protein_families(household.id),
                max_minutes=day_rules.side_minutes,
            )
        rows = [placed]
        if result.extra.use == DAY and result.extra.day is not None:
            rows.append(
                PlanDayFields(
                    day=result.extra.day,
                    dinner=None,
                    leftovers_servings=result.extra.servings,
                    leftovers_of=day,
                )
            )
        if plan.status == HAND:
            await self._plans.save_hand_day(household.id, placed)
        else:
            await self._plans.save_days(household.id, plan.id, rows)
        released = [other.day for other in plan.days if other.leftovers_of == day and other.day != result.extra.day]
        if released:
            await self.repropose(household.id, released, only_plan=plan.id)
        await self._sync_boxes(household.id, dropped={day})
        self._calendar_sync.wake(household.id)

    def _free_days(
        self, plan: StoredPlan, events: Sequence[StoredEvent], day: date, today: date, rules: Rules
    ) -> list[date]:
        """The days that can become the leftovers day of a dinner placed on `day` by hand: within the fridge window
        after it, in the plan, from today on, with no dinner (flagged, or planned as leftovers of this very day), no
        event, not emptied by hand, and not another day's leftovers. A hand-placed dinner is never taken."""
        with_events = {event.day for event in events}
        free = []
        for offset in range(1, FRIDGE_DAYS + 1):
            other = day + timedelta(days=offset)
            if other > plan.last_day or other < today or other in with_events:
                continue
            planned = next((planned for planned in plan.days if planned.day == other), None)
            if planned is None or planned.dinner is not None or planned.emptied_by_hand or planned.meals:
                continue
            if planned.leftovers_of is not None and planned.leftovers_of != day:
                continue
            free.append(other)
        return free

    def _feeds(
        self,
        recipe: StoredRecipe,
        plan: StoredPlan,
        events: Sequence[StoredEvent],
        settings: StoredSettings,
        day: date,
        side_recipes: SideRecipes,
    ) -> Extra:
        """The day without cooking (#343) that would eat the leftovers of the recipe when it is placed on `day`: one
        within the fridge window after it that has nothing else to eat (flagged, or eating from this very day)."""
        window = [day + timedelta(days=offset) for offset in range(1, FRIDGE_DAYS + 1)]
        for rules in event_rules([other for other in window if other <= plan.last_day], _rules(settings), events):
            planned = next((planned for planned in plan.days if planned.day == rules.day), None)
            if not rules.wants_food or planned is None or planned.dinner is not None:
                continue
            if planned.meals or planned.emptied_by_hand or planned.leftovers_of not in (None, day):
                continue
            if side_recipes.fit_without_cooking(_candidate(recipe, {})):
                return Extra(DAY, rules.servings or settings.default_servings, rules.day)
        return NO_EXTRA

    def _settled(
        self,
        recipe: StoredRecipe,
        day_rules: DayRules,
        plan: StoredPlan,
        events: Sequence[StoredEvent],
        settings: StoredSettings,
        free: Sequence[date],
        freezer: _Freezer,
        left: Stock,
        side_recipes: SideRecipes,
    ) -> Settled:
        """The extra a recipe would get on the day and the servings it ends up with, from the stock `left` (it isn't
        used up). The leftovers days of events eating from the day are `fixed`, since the event decides the day. A free
        day without time for the sides it would make isn't used (#340)."""
        limits = {
            rule.day: rule.max_minutes for rule in event_rules(free, _rules(settings), events)
        }  # `free` has no events, so these are the weekdays' limits
        as_candidate = _candidate(recipe, {})
        return settle(
            # A hand-added dinner has no extra: nothing eats from it and no box is made for a surplus.
            leftover_friendly=recipe.leftover_friendly and plan.status != HAND,
            freezable=recipe.freezable,
            own=day_rules.servings or settings.default_servings,
            fixed=_event_eaters(plan.days, events).get(day_rules.day, 0),
            day_servings=settings.default_servings,
            make_leftovers=settings.always_make_leftovers,
            free=[other for other in free if side_recipes.fit_leftovers(as_candidate, limits[other])],
            fit=lambda total: pack_offer(freezer.needs(recipe.id, total), left),
            feeds=self._feeds(recipe, plan, events, settings, day_rules.day, side_recipes),
        )

    async def _sync_boxes(self, household_id: str, dropped: Collection[date] = ()) -> bool:
        """Make the planned freezer boxes the plans' dinners ask for: every cooking day from today on whose extra goes
        to the freezer, in the draft and the active plan (where both have a date, the draft's day decides). A box on a
        day in `dropped` is made anew, which drops its reservations. It ends in `_hold`, and answers what that does. The
        caller holds `lock_plans`."""
        today = await self._plans.today()
        # A day that has passed is eaten: its boxes are marked eaten, and its planned boxes are ordinary ones (#20).
        await self._meals.eat_past(household_id, today)
        wanted: dict[date, PlannedBoxFields] = {}
        replaced: list[tuple[date, date]] = []
        for status in (DRAFT, ACTIVE):
            plan = await self._plans.find_current(household_id, status, today)
            if plan is None:
                continue
            events = await self._events.list_between(household_id, plan.first_day, plan.last_day)
            kinds: dict[date, set[str]] = defaultdict(set)
            for event in events:
                kinds[event.day].add(event.kind)
            sources = {
                event.source_day for event in events if event.kind == "needLeftovers" and event.source_day is not None
            }
            for day in plan.days:
                if day.day < today or any(first <= day.day <= last for first, last in replaced):
                    continue
                if (
                    cooks(day, kinds[day.day])
                    and day.dinner.extra_freezer_servings
                    and day.day not in sources
                    and not any(other.leftovers_of == day.day for other in plan.days)
                ):
                    wanted[day.day] = PlannedBoxFields(
                        recipe_id=day.dinner.recipe_id, servings=day.dinner.extra_freezer_servings
                    )
            replaced.append((plan.first_day, plan.last_day))
        await self._meals.sync_planned(household_id, wanted, from_day=today, dropped=dropped)
        # A freezer event whose planned boxes were all dropped has nothing to eat: it goes, and its days are planned
        # as usual again.
        if emptied := await self._events.delete_without_meals(household_id):
            await self.repropose(household_id, emptied)
        return await self._hold(household_id)

    async def settle(self, household_id: str) -> None:
        """Bring the household's stash in step with its plans, as every change to a day does at its end: the packs of
        the active plan's dinners deducted, the packs of dinners that went put back, and what has passed eaten (#20).
        The stash worker runs it; it is safe to run any time, and writes nothing when nothing changed. The caller
        commits."""
        await self._plans.lock_plans(household_id)
        await self._sync_boxes(household_id)

    async def _standing(self, household_id: str, *, lock: bool = True) -> Standing | None:
        """What a change is compared by (#80): the confirmed dinners from today on with the ingredients they need, and
        the shopping lists with every row. None when the service has no shopping lists. The caller holds
        `lock_plans`; with `lock` the lists are locked too, in the order the rebuild takes them."""
        if self._shopping_lists is None:
            return None
        lists, items = await self._shopping_lists.standing(household_id, lock=lock)
        today = await self._plans.today()
        recipes = {recipe.id: recipe for recipe in await self._recipes.list_for_household(household_id)}
        dinners = tuple(
            (
                dinner.day,
                dinner.recipe_id,
                frozenset(dinner_lines(recipes, dinner.recipe_id, min(1, dinner.servings), dinner.sides)),
            )
            for dinner in await self.cooking_dinners(household_id, today)
        )
        return Standing(dinners, lists, items)

    async def watched[T](self, household_id: str, edit: Callable[[], Awaitable[T]]) -> tuple[T, UnusedBought | None]:
        """Run `edit`, a change to the active plan's dinners, and say what it left of what was bought (#80). Both
        standings are read under `lock_plans` and the lists' locks, in the transaction of the edit, which rebuilds the
        lists itself (`_hold`), so a read after the answer shows them. They are rebuilt before it too: just after
        midnight, or with a pack just added, what was eaten or frozen would count as left over by the edit (#395)."""
        await self._plans.lock_plans(household_id)
        await self._rebuild_shopping(household_id)
        before = await self._standing(household_id)
        result = await edit()
        if before is None:
            return result, None
        after = await self._standing(household_id, lock=False)
        assert after is not None
        found = unused_bought(before, after)
        return result, None if found is None else UnusedBought.model_validate(found)

    async def _unused(self, household_id: str) -> frozenset[UUID]:
        """The ingredients that were bought and that no dinner needs any more: the re-roll and the candidates prefer
        recipes that use them (#80)."""
        standing = await self._standing(household_id, lock=False)
        return frozenset() if standing is None else unused_ingredients(standing)

    async def shopping_wanted(self, household_id: str) -> Wanted:
        """The shopping lists the household should have and what each holds (#76). The dinners are the confirmed ones
        from today on (`cooking_dinners`: the active plan's and the hand-added ones, so hand-added days count with or
        without an active plan), at the servings they are cooked at, and the packs are the ones `PlanDinner.packs`
        shows. A draft takes nothing from them: it holds no pack until it is confirmed. The days before today come
        along as `past`, for a list that has not stored what its days need (#395); they cost no query."""
        today = await self._plans.today()
        active = await self._plans.find_current(household_id, ACTIVE, today)
        dinners = await self._claims(household_id, today, CONFIRMED_STATUSES, since=date.min)
        coming = [dinner for dinner in dinners if dinner.day >= today]
        if active is None and not coming:
            return Wanted((), {})
        stored = await self._packs.list_for_household(household_id)
        freezer = await self._freezer(household_id, stored)
        packs = freezer.assign(coming)[0] if freezer.stock else {}
        # What a dinner claims and hasn't deducted yet isn't free.
        claimed: dict[UUID, int] = defaultdict(int)
        for pack in (pack for taken in packs.values() for pack in taken if not pack.deducted):
            claimed[pack.pack_id] += pack.amount
        settings = await self._settings.get(household_id) or DEFAULT_SETTINGS
        recipes = {recipe.id: recipe for recipe in await self._recipes.list_for_household(household_id)}
        ingredients = {i.id: i for i in await self._ingredients.list_for_household(household_id)}
        return build_wanted(
            None if active is None else PlanSpan(active.id, active.first_day, active.last_day),
            dinners,
            packs,
            recipes,
            ingredients,
            today=today,
            big_weekday=WEEKDAYS.index(settings.big_shopping_day),
            weekly_weekday=WEEKDAYS.index(settings.weekly_shopping_day),
            new_packs={
                pack.id: NewPack(pack.ingredient_id, pack.size, pack.counted, pack.left - claimed[pack.id])
                for pack in stored
                if pack.size > pack.counted
            },
        )

    async def _rebuild_shopping(self, household_id: str) -> None:
        if self._shopping_lists is not None:
            wanted = await self.shopping_wanted(household_id)
            await self._shopping_lists.sync(household_id, wanted)
            # The new packs have used up what was bought, in this transaction, and never do again.
            if wanted.counted:
                await self._packs.set_counted(household_id, wanted.counted)

    async def _hold(self, household_id: str) -> bool:
        """Make the stash and the shopping lists match the active plan: first the sides of the days that eat leftovers
        (`_sync_day_sides`), then `_hold_packs`, then the lists are rebuilt (#76). Whether the sides of any day changed.
        The caller holds `lock_plans`."""
        changed = await self._sync_day_sides(household_id)
        await self._hold_packs(household_id)
        await self._rebuild_shopping(household_id)
        return changed

    async def _sync_day_sides(self, household_id: str) -> bool:
        """Bring the sides of the draft's and the active plan's leftovers days and freezer days, from today on, in step
        with what they eat (#340): a day that eats another recipe than its sides were picked for gets new ones, a day
        whose cooking day replaced a varied side it eats gets a varied side again, and a day that eats nothing any more
        has none (`eating_sides`). Whether any day changed. The caller holds `lock_plans`."""
        today = await self._plans.today()
        active = await self._plans.find_current(household_id, ACTIVE, today)
        draft = await self._plans.find_current(household_id, DRAFT, today)
        if not any(
            day.dinner is None and day.day >= today for plan in (draft, active) if plan is not None for day in plan.days
        ):
            return False
        hand = await self._plans.get_hand(household_id)
        stored = {recipe.id: recipe for recipe in await self._recipes.list_for_household(household_id)}
        candidates = {recipe.id: _candidate(recipe, {}) for recipe in stored.values()}
        side_recipes = SideRecipes.of(stored.values())
        lines = {recipe.id: frozenset(line.ingredient_id for line in recipe.lines) for recipe in stored.values()}
        rules = _rules(await self._settings.get(household_id) or DEFAULT_SETTINGS)
        changed = False
        for plan in (draft, active):
            if plan is None:
                continue
            events = await self._events.list_between(household_id, plan.first_day, plan.last_day)
            eating = eating_days(plan.days, events, _outside_days(plan, active, hand))
            days = {day.day: day for day in plan.days}
            for day in plan.days:
                if day.day < today:
                    continue
                meal = eating.get(day.day)
                recipe = None if meal is None or meal.recipe_id is None else candidates.get(meal.recipe_id)
                sides: tuple[DaySide, ...] = ()
                if meal is None or recipe is None:
                    if day.sides_recipe_id is None:
                        continue
                elif not outdated(meal, recipe):
                    continue
                else:
                    [day_rules] = event_rules([day.day], rules, events)
                    picked = eating_sides(
                        meal,
                        recipe,
                        days=list(days.values()),
                        candidates=candidates,
                        side_ingredient_ids=lines,
                        side_recipes=side_recipes,
                        max_minutes=day_rules.side_minutes,
                        random=self._random,
                    )
                    locked = await self._sides_locked(Household(id=household_id, user_id=""), [s.side for s in picked])
                    sides = tuple(side for side in picked if side.side in locked)
                recipe_id = None if recipe is None else recipe.id
                await self._plans.set_day_sides(household_id, plan.id, day.day, recipe_id, sides)
                days[day.day] = replace(day, sides=sides, sides_recipe_id=recipe_id)
                changed = True
        return changed

    async def not_cooking_days(self, household_id: str, today: date) -> NotCookingDays:
        """The active plan's days from `today` on that cook no main, for their calendar entries
        (app/services/calendar_sync.py). What a day has is decided as `to_model` decides it."""
        plan = await self._plans.find_current(household_id, ACTIVE, today)
        if plan is None:
            return NotCookingDays()
        events = await self._events.list_between(household_id, plan.first_day, plan.last_day)
        kinds: dict[date, set[str]] = defaultdict(set)
        for event in events:
            kinds[event.day].add(event.kind)
        eating = eating_days(plan.days, events, await self._days_outside(household_id, plan))
        without_dinner = tuple(
            day.day
            for day in plan.days
            if day.day >= today and day.day not in eating and not has_own_dinner(day, kinds[day.day])
        )
        meals = [meal for day, meal in eating.items() if day >= today]
        if not meals:
            return NotCookingDays(without_dinner=without_dinner)
        names = {recipe.id: recipe.name for recipe in await self._recipes.list_for_household(household_id)}
        names |= {i.id: i.name for i in await self._ingredients.list_for_household(household_id)}

        def name(side: PreferredSideFields) -> str:
            return names[side.recipe_id if isinstance(side, RecipeSideFields) else side.ingredient_id]

        eaten_dinners = (
            EatenDinner(
                day=meal.day.day,
                recipe_id=meal.recipe_id,
                from_freezer=meal.cooking_day is None,
                # Two boxes of one recipe are one name.
                eats=tuple(dict.fromkeys(eaten.recipe_name for eaten in meal.meals))
                or (
                    meal.recipe_name,
                    *(name(side.side) for side in meal.sides if side.leftovers),
                ),
                makes=tuple(map(name, meal.made)),
            )
            for meal in meals
        )
        return NotCookingDays(tuple(sorted(eaten_dinners, key=lambda dinner: dinner.day)), without_dinner)

    async def _hold_packs(self, household_id: str) -> None:
        """Make what the active plan's days have deducted match their dinners. A day whose dinner is what its rows
        were taken for keeps them (so nothing is deducted twice); the rows of any other day, a day that went, and a
        dinner that changed, are deleted (the packs are back), and the days with no rows take their packs from what is
        left. A day that finds no pack holds nothing and claims on read. The caller holds `lock_plans`; the packs are
        locked here, in that order."""
        today = await self._plans.today()
        packs = await self._packs.lock_all(household_id)
        if not packs:
            return
        # A day that has passed is eaten: its packs are gone for good.
        await self._packs.settle_past(household_id, today)
        packs = await self._packs.list_for_household(household_id)
        deductions = await self._packs.deductions(household_id)
        claims = await self._claims(household_id, today, CONFIRMED_STATUSES)
        if not claims and not deductions:
            return
        freezer = await self._freezer(household_id, packs, deductions)
        assigned, _, kept = freezer.resolve(claims)
        remove = {key for key in freezer.held if key not in kept}
        add = []
        for claim in claims:
            key = (claim.plan_id, claim.day)
            amounts: dict[UUID, int] = {}
            # What isn't deducted yet: the packs of a day that holds nothing, and a held day's top-up. A day that gave
            # only some of its packs back has its rows written again, with the ones it still holds.
            for pack in assigned.get(key, ()):
                if not pack.deducted or key in remove:
                    amounts[pack.pack_id] = amounts.get(pack.pack_id, 0) + pack.amount
            add.extend(
                StoredDeduction(claim.plan_id, claim.day, pack_id, amount, _signature(claim))
                for pack_id, amount in amounts.items()
            )
        if remove or add:
            await self._packs.write_deductions(household_id, remove, add)

    async def _saved(self, household: Household, plan_id: UUID) -> Plan:
        saved = await self._plans.get(household.id, plan_id)
        if saved is None:
            raise AssertionError("The plan is gone, although the household's plans were locked.")
        return await self._model(household.id, saved)

    async def reroll(self, household: Household, plan_id: UUID, day: date) -> Plan:
        """Give a day another main, picked at random among those that pass every rule of the day (the candidates
        with no broken rules), other than the one it has. 409 when there is none, and nothing changes.

        Works on a day that cooks its own recipe and on an empty day, from today on. Among the passing mains the
        pick is at random among those with the best freezer coverage. Locks as `set_dinner`: the
        household's plans, the picked recipe FOR SHARE, then its side, before the day is written. The pick is
        checked again once its recipe is locked, so a recipe changed or deleted meanwhile is passed over.
        """
        today = await self._plans.today()
        await self._lock(household.id)
        plan, planned = await self._plan_day(household, plan_id, day)
        if day < today:
            raise unprocessable(PAST_DAY.format(day=day.isoformat(), today=today.isoformat()))
        events = await self._events.list_between(household.id, day, day)
        if any(event.kind in NOT_COOKING for event in events):
            raise unprocessable(NOT_COOKING_DAY.format(day=day.isoformat()))
        settings = await self._settings.get(household.id) or DEFAULT_SETTINGS
        rules = _rules(settings)
        [day_rules] = event_rules([day], rules, events)
        families = await self._ingredients.protein_families(household.id)
        fresh_ids = await self._fresh_ingredients(household.id)
        current = None if planned.dinner is None else planned.dinner.recipe_id
        stored = await self._recipes.list_for_household(household.id)
        by_id = {recipe.id: _candidate(recipe, families, fresh_ids) for recipe in stored}
        reach = timedelta(days=rules.longest_gap)
        cooking = await self._plans.cooking_days_around(household.id, plan, day - reach, day + reach)
        nearby = nearby_of(day, (_planned_as(other, recipe_id, by_id.get(recipe_id)) for other, recipe_id in cooking))
        side_recipes = SideRecipes.of(stored)
        # In name order, so a seeded random picks the same one.
        passing = [
            by_id[recipe.id]
            for recipe in stored
            if not recipe.is_side
            and recipe.id != current
            and can_have(by_id[recipe.id], day_rules, side_recipes)
            and not broken_rules(by_id[recipe.id], day_rules, rules, nearby, side_recipes)
        ]
        # The best freezer coverage first, from the stock the plan's other days leave, then the day's freshness
        # preference among those, as the planner picks.
        freezer = await self._freezer(household.id)
        left = await self._stock_left(household.id, today, freezer, without=(plan.id, day))
        all_events = await self._events.list_between(household.id, plan.first_day, plan.last_day)
        free = self._free_days(plan, all_events, day, today, rules)
        # The best coverage at the servings the dinner would get.
        unused = await self._unused(household.id)
        by_stored = {recipe.id: recipe for recipe in stored}
        ranks = {}
        for recipe in passing:
            settled = self._settled(
                by_stored[recipe.id], day_rules, plan, all_events, settings, free, freezer, left, side_recipes
            )
            ranks[recipe.id] = (
                COVERAGE_RANK[coverage_of(freezer.needs(recipe.id, settled.total), left)[0]],
                # Then the recipes that use goods that were bought and are left over (#80).
                not _uses(by_stored[recipe.id], unused),
            )
        shopping = await self._shopping(household.id, plan.first_day)
        while passing:
            # Narrowed by coverage, then by freshness; never the list itself: when the favoured ones are gone
            # (locked away or changed meanwhile), the rest are still tried.
            best = min(ranks[recipe.id] for recipe in passing)
            covered = [recipe for recipe in passing if ranks[recipe.id] == best]
            pick = self._random.choice(prefer_fresh(covered, day, shopping=shopping, freshness=self._freshness))
            passing.remove(pick)
            locked = await self._recipes.get_locked(household.id, pick.id, for_change=False)
            if locked is None or locked.is_side:
                continue
            fresh = await self._recipes.get(household.id, pick.id)
            if fresh is None:
                continue
            candidate = _candidate(fresh, families, fresh_ids)
            if not can_have(candidate, day_rules, side_recipes) or broken_rules(
                candidate, day_rules, rules, nearby, side_recipes
            ):
                continue
            return await self._place(household, plan, day_rules, settings, fresh, stored)
        if planned.meals:
            # No recipe passes, so the planner's fallback runs again for a day it gave ready-made meals: other boxes,
            # never the ones the day has (#239). Without any, the day keeps its boxes.
            ready = await self._ready_stock(
                household.id, today, [(plan.id, day)], avoid={meal.id for meal in planned.meals}
            )
            mains = [by_id[recipe.id] for recipe in stored if not recipe.is_side]
            servings = day_rules.servings or settings.default_servings
            if meals := ready.take(servings, ready_recipes(day_rules, mains, side_recipes)):
                await self._plans.save_days(household.id, plan.id, [PlanDayFields(day=day, dinner=None, meals=meals)])
                await self._hold(household.id)
                self._calendar_sync.wake(household.id)
                return await self._saved(household, plan.id)
        raise conflict(NO_PASSING_RECIPE.format(day=day.isoformat()), code=ProblemCode.NO_PASSING_RECIPE)

    async def clear_dinner(self, household: Household, plan_id: UUID, day: date) -> Plan:
        """Take a day's dinner away, from today on: the day stays empty, without a flag, until a dinner is placed
        there by hand. Writing no recipe or side needs no lock but the household's plans."""
        today = await self._plans.today()
        await self._plans.lock_plans(household.id)
        plan, _ = await self._plan_day(household, plan_id, day)
        await self._empty_day(household, plan, day, today)
        return await self._saved(household, plan.id)

    async def clear_day_dinner(self, household: Household, day: date) -> None:
        """`clear_dinner` for a date with no plan id (#135): a day of the active plan stays, without a dinner; a
        hand-added day is deleted. A date with neither changes nothing."""
        today = await self._plans.today()
        await self._plans.lock_plans(household.id)
        plan, _ = await self._day_target(household.id, day, today)
        await self._empty_day(household, plan, day, today)

    async def _empty_day(self, household: Household, plan: StoredPlan, day: date, today: date) -> None:
        """Take a day's dinner away, from today on. The caller holds `lock_plans`."""
        if day < today:
            raise unprocessable(PAST_DAY.format(day=day.isoformat(), today=today.isoformat()))
        events = await self._events.list_between(household.id, day, day)
        if any(event.kind in NOT_COOKING for event in events):
            raise unprocessable(NOT_COOKING_DAY.format(day=day.isoformat()))
        if plan.status == HAND:
            if not await self._plans.delete_hand_day(household.id, day):
                return
        else:
            await self._plans.save_days(
                household.id, plan.id, [PlanDayFields(day=day, dinner=None, emptied_by_hand=True)]
            )
        await self._sync_boxes(household.id, dropped={day})
        self._calendar_sync.wake(household.id)

    async def list_days(self, household: Household, since: date, until: date) -> list[PlanDay]:
        """The days from `since` to `until` that are the active plan's (gaps too) or hand-added (#135), earliest first,
        as `Plan` shows them. A draft's days are never listed."""
        if until < since:
            raise unprocessable(RANGE_ORDER)
        if (until - since).days + 1 > MAX_LIST_DAYS:
            raise unprocessable(RANGE_TOO_LONG.format(limit=MAX_LIST_DAYS))
        today = await self._plans.today()
        plans = await self._plans.planned_days_between(household.id, since, until)
        if not plans:
            return []
        assigned = await self._assignment(household.id, today)
        listed: dict[date, PlanDay] = {}
        # Plans first, the hand-added days last: should a date ever be in both, the plan's day is the one shown.
        for plan in sorted(plans, key=lambda plan: plan.status == HAND):
            if plan.status == HAND:
                # Only the days asked for are read: the household may have hand-added days far away.
                days = tuple(day for day in plan.days if since <= day.day <= until)
                if not days:
                    continue
                plan = replace(plan, days=days, first_day=days[0].day, last_day=days[-1].day)
            for planned in (await self._model(household.id, plan, assigned, today=today)).days:
                if since <= planned.date <= until:
                    listed.setdefault(planned.date, planned)
        return [listed[day] for day in sorted(listed)]

    async def _day_target(self, household_id: str, day: date, today: date) -> tuple[StoredPlan, PlanDayFields]:
        """The plan a date belongs to, and its day: the active plan when the date is inside its span (its first to its
        last day, gaps included), otherwise the household's hand-added days seen from that date (`_hand_view`), whether
        or not the date has a dinner yet (#135)."""
        active = await self._plans.find_current(household_id, ACTIVE, today)
        if active is not None and active.first_day <= day <= active.last_day:
            return active, _day(active, day)
        view = self._hand_view(await self._plans.get_hand(household_id), day)
        return view, view.days[0]

    async def _day_model(self, household_id: str, day: date, today: date) -> PlanDay:
        """The day as the API shows it, read again after a change."""
        plan, _ = await self._day_target(household_id, day, today)
        shown = (await self._model(household_id, plan)).days
        return next(planned for planned in shown if planned.date == day)

    async def swap(self, household: Household, plan_id: UUID, body: PlanSwap) -> Plan:
        """Swap two days' dinners, or move a dinner to an empty day, whatever rules that breaks.

        Only the recipes move, each with its sides; each day keeps its own servings, and an empty day takes the
        dinner at its own (its more-servings event's, or the default). The day a dinner moves away from is left
        emptied by hand. Locks, in this order: the household's plans, both recipes FOR SHARE, then their sides FOR
        SHARE, before the days are written (referenced rows before the referencing ones, as a delete takes them).
        The plan is read again once they are locked, since a recipe deleted meanwhile has emptied its days.
        """
        first, second = body.from_, body.to
        _accept(same_day_refusal(first, second))
        today = await self._plans.today()
        await self._lock(household.id)
        plan = await self._plans.get(household.id, plan_id)
        if plan is None:
            raise not_found(NOT_FOUND)
        events = await self._events.list_between(household.id, min(first, second), max(first, second))
        kinds: dict[date, set[str]] = defaultdict(set)
        for event in events:
            kinds[event.day].add(event.kind)
        swap = SwapDays(plan.first_day, plan.last_day, kinds, today)
        _accept(swap.refusal(first, second))

        for day in (first, second):
            dinner = _day(plan, day).dinner
            if dinner is not None and dinner.recipe_id is not None:
                await self._recipes.get_locked(household.id, dinner.recipe_id, for_change=False)
        sides: dict[date, tuple[PreferredSideFields, ...]] = {}
        for day in (first, second):
            dinner = _day(plan, day).dinner
            if dinner is not None:
                sides[day] = await self._sides_locked(household, dinner.sides)
        plan = await self._plans.get(household.id, plan_id)
        if plan is None:
            raise AssertionError("The plan is gone, although the household's plans were locked.")
        moving, other = (
            None if dinner is None else replace(dinner, sides=sides.get(day, ()))
            for day, dinner in ((day, _day(plan, day).dinner) for day in (first, second))
        )
        stored = await self._recipes.list_for_household(household.id)
        side_recipes = SideRecipes.of(stored)
        candidates = {recipe.id: _candidate(recipe, {}) for recipe in stored}
        _accept(swap.dinners_refusal(first, second, moving, other, candidates, side_recipes))
        if moving is None:
            raise AssertionError("A day without a dinner was accepted as the day a dinner moves from.")
        # A leftovers day keeps its cooking day's date, so a date that has one decides its extra: a dinner arriving
        # there loses its own freezer extra. Otherwise the extra (freezer or none) goes with the dinner.
        with_leftovers = {day.leftovers_of for day in plan.days if day.leftovers_of is not None}

        def arriving(dinner: PlanDinnerFields, day: date) -> PlanDinnerFields:
            extra = None if day in with_leftovers else dinner.extra_freezer_servings
            return replace(dinner, extra_freezer_servings=extra, sides_for_freezer=False)

        settings = await self._settings.get(household.id) or DEFAULT_SETTINGS
        first_rules, second_rules = event_rules([first, second], _rules(settings), events)

        def fitted(dinner: PlanDinnerFields, day_rules: DayRules) -> PlanDinnerFields:
            """The dinner with the sides it has on the day, which can have it (`dinners_refusal`)."""
            recipe = next((recipe for recipe in stored if recipe.id == dinner.recipe_id), None)
            if recipe is None:
                return dinner
            chosen = self._sides_for(day_rules, recipe, dinner.sides, side_recipes, plan.days, stored)
            if chosen is None:
                raise AssertionError("The day can't have the dinner, although the swap was accepted.")
            return replace(dinner, sides=chosen)

        moving = fitted(moving, second_rules)
        if other is not None and other.recipe_id is not None:
            other = fitted(other, first_rules)
            days = [
                PlanDayFields(day=first, dinner=arriving(replace(other, servings=moving.servings), first)),
                PlanDayFields(day=second, dinner=arriving(replace(moving, servings=other.servings), second)),
            ]
        else:
            days = [
                PlanDayFields(day=first, dinner=None, emptied_by_hand=True),
                PlanDayFields(
                    day=second,
                    dinner=arriving(
                        replace(moving, servings=second_rules.servings or settings.default_servings), second
                    ),
                ),
            ]
        await self._plans.save_days(household.id, plan.id, days)
        await self._sync_boxes(household.id, dropped={first, second})
        self._calendar_sync.wake(household.id)
        return await self._saved(household, plan.id)

    async def set_extra(self, household: Household, plan_id: UUID, day: date, body: PlanDayExtraInput) -> Plan:
        """Choose where a cooking day's extra servings go: a leftovers day within the fridge window after it, the
        freezer (a freezable recipe), or nowhere. On the draft and the active plan, from today on.

        The extra's servings are the eating day's own servings (the default) for a day, and the dinner's own servings
        again for the freezer; the pack's servings aren't worked out again. A day that ate the extra before is proposed
        again. Locks, in this order: the household's plans, then the dinner's recipe FOR SHARE (so its tags stay),
        before the days and the planned boxes are written."""
        today = await self._plans.today()
        await self._lock(household.id)
        plan, planned = await self._plan_day(household, plan_id, day)
        if day < today:
            raise unprocessable(PAST_DAY.format(day=day.isoformat(), today=today.isoformat()))
        events = await self._events.list_between(household.id, plan.first_day, plan.last_day)
        kinds = {event.day: set() for event in events}
        for event in events:
            kinds[event.day].add(event.kind)
        dinner = planned.dinner
        if not cooks(planned, kinds.get(day, ())) or dinner is None or dinner.recipe_id is None:
            raise unprocessable(NOT_COOKING_ITS_OWN.format(day=day.isoformat()))
        if await self._recipes.get_locked(household.id, dinner.recipe_id, for_change=False) is None:
            raise unprocessable(NOT_COOKING_ITS_OWN.format(day=day.isoformat()))
        recipe = await self._recipes.get(household.id, dinner.recipe_id)
        if recipe is None:
            raise unprocessable(NOT_COOKING_ITS_OWN.format(day=day.isoformat()))
        eating = planner_eaters(plan.days, events).get(day, [])
        event_source = any(event.kind == "needLeftovers" and event.source_day == day for event in events)
        if event_source or not (recipe.leftover_friendly or eating or dinner.extra_freezer_servings):
            raise unprocessable(NO_EXTRA_TO_PLACE.format(day=day.isoformat()))

        choice = body.root
        chosen: date | None = None
        freezer_servings: int | None = None
        match choice.use:
            case "freezer":
                if not recipe.freezable:
                    raise unprocessable(NOT_FREEZABLE.format(recipe=dinner.recipe_name))
                freezer_servings = min(dinner.servings, MEAL_MAX)
            case "day":
                chosen = choice.date
                self._check_extra_day(plan, events, kinds, day, chosen, today, [eater.day for eater in eating])
            case _:
                pass

        current = dinner.extra_freezer_servings
        previous = [eater.day for eater in eating]
        if (
            (chosen is not None and previous == [chosen])
            or (freezer_servings is not None and current == freezer_servings)
            or (chosen is None and freezer_servings is None and not previous and not current)
        ):
            return await self._model(household.id, plan)

        if current and freezer_servings is None:
            box = await self._meals.planned_box(household.id, day)
            reserved = {} if box is None else await self._events.reserved(household.id, [box])
            if box is not None and box in reserved:
                raise conflict(
                    f"The planned box of {day.isoformat()} is reserved: {reserved[box].day.isoformat()} eats it.",
                    code=ProblemCode.PLANNED_MEAL_RESERVED,
                )
        settings = await self._settings.get(household.id) or DEFAULT_SETTINGS
        rows = [
            PlanDayFields(
                day=day, dinner=replace(dinner, extra_freezer_servings=freezer_servings, sides_for_freezer=False)
            )
        ]
        if chosen is not None:
            [chosen_rules] = event_rules([chosen], _rules(settings), events)
            servings = chosen_rules.servings or settings.default_servings
            rows.append(PlanDayFields(day=chosen, dinner=None, leftovers_servings=servings, leftovers_of=day))
        await self._plans.save_days(household.id, plan.id, rows)
        released = [other for other in previous if other != chosen]
        if released:
            # The household moved the extra away from those days, so this dinner isn't theirs again.
            await self.repropose(household.id, released, only_plan=plan.id, not_from={day})
        await self._sync_boxes(household.id)
        self._calendar_sync.wake(household.id)
        return await self._saved(household, plan.id)

    def _check_extra_day(
        self,
        plan: StoredPlan,
        events: Sequence[StoredEvent],
        kinds: Mapping[date, Collection[str]],
        day: date,
        chosen: date,
        today: date,
        own_eaters: Sequence[date],
    ) -> None:
        """422 unless `chosen` can be the leftovers day of the dinner on `day`."""
        if not plan.first_day <= chosen <= plan.last_day or not 1 <= (chosen - day).days <= FRIDGE_DAYS:
            raise unprocessable(EXTRA_DAY_OUT_OF_REACH.format(chosen=chosen.isoformat(), day=day.isoformat()))
        if chosen < today:
            raise unprocessable(PAST_DAY.format(day=chosen.isoformat(), today=today.isoformat()))
        if chosen not in own_eaters and not may_eat_extra(kinds.get(chosen, ())):
            raise unprocessable(EXTRA_DAY_HAS_EVENT.format(chosen=chosen.isoformat()))
        target = _day(plan, chosen)
        if target.leftovers_of is not None and chosen not in own_eaters:
            raise unprocessable(EXTRA_DAY_EATS_OTHERS.format(chosen=chosen.isoformat()))
        if any(other.leftovers_of == chosen for other in plan.days) or any(
            event.kind == "needLeftovers" and event.source_day == chosen for event in events
        ):
            raise unprocessable(EXTRA_DAY_IS_A_SOURCE.format(chosen=chosen.isoformat()))

    async def _with_new_sides(
        self,
        household: Household,
        plan: StoredPlan,
        placed: PlanDayFields,
        recipes: Sequence[StoredRecipe],
        families: dict[UUID, UUID],
        *,
        max_minutes: int | None,
    ) -> PlanDayFields:
        """The placed day with sides picked as the planner picks them (`pick_sides`), the plan's other days, with their
        recipes and sides, being what the plan already needs. `max_minutes` is the longest a side may take that day
        (`DayRules.side_minutes`). A side recipe deleted since it was read is no longer a side: the dinner goes without
        it."""
        days = [placed if other.day == placed.day else other for other in plan.days]
        [picked] = [
            day
            for day in pick_sides(
                days,
                [_candidate(recipe, families) for recipe in recipes],
                side_recipes={recipe.id: frozenset(line.ingredient_id for line in recipe.lines) for recipe in recipes},
                random=self._random,
                only=[placed.day],
                limits={placed.day: max_minutes},
                side_times=SideRecipes.of(recipes),
            )
            if day.day == placed.day
        ]
        if picked.dinner is None:
            return picked
        return replace(
            picked, dinner=replace(picked.dinner, sides=await self._sides_locked(household, picked.dinner.sides))
        )

    async def _plan_day(self, household: Household, plan_id: UUID, day: date) -> tuple[StoredPlan, PlanDayFields]:
        """The plan and its day. 404 for a plan the household doesn't have, or a date outside its period."""
        plan = await self._plans.get(household.id, plan_id)
        if plan is None:
            raise not_found(NOT_FOUND)
        planned = next((planned for planned in plan.days if planned.day == day), None)
        if planned is None:
            raise not_found(
                DAY_NOT_FOUND.format(
                    day=day.isoformat(), first_day=plan.first_day.isoformat(), last_day=plan.last_day.isoformat()
                )
            )
        return plan, planned
