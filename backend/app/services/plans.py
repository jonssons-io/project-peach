"""Plan service — starting a plan (the planner's draft), confirming it, discarding it, changing a day's side or its
dinner (picked from the day's candidates), and proposing days again when their events change."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from random import Random
from uuid import UUID

from app.generated.models import (
    CurrentPlans,
    IngredientSide,
    Plan,
    PlanDayDinnerInput,
    PlanDaySideInput,
    PlanInput,
    PlanLengthSuggestion,
    ProblemCode,
    RecipeSide,
    SlotCandidate,
)
from app.repositories.protocols import (
    EventRepositoryProtocol,
    FreezerPackRepositoryProtocol,
    IngredientRepositoryProtocol,
    IngredientSideFields,
    LimitedTimeReason,
    PlanDayFields,
    PlanDinnerFields,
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
    StoredEvent,
    StoredPlan,
    StoredRecipe,
    StoredSettings,
    WeekdayTimeReason,
)
from app.services.calendar_trigger import CalendarSyncTriggerProtocol, NoCalendarSync
from app.services.errors import conflict, not_found, unprocessable
from app.services.household import Household
from app.services.plan_length import MAX_PLAN_DAYS, amounts_per_serving, freezer_dinners, suggested_days
from app.services.planner import (
    Candidate,
    CandidateReason,
    History,
    MissingTagReason,
    Planned,
    Rules,
    SpecialRecipeReason,
    days_of,
    event_rules,
    nearby_of,
    pick_sides,
    propose,
    rank,
)
from app.services.recipes import main_protein
from app.services.settings import DEFAULT_SETTINGS

DRAFT = "draft"
ACTIVE = "active"

NOT_FOUND = "Plan not found."
DAY_NOT_FOUND = "The plan has no day {day}: it runs from {first_day} to {last_day}."
PAST_DAY = "{day} is before today ({today}). Days before today can't change."
NO_DINNER = "{day} has no dinner, so it has no side."
LEFTOVERS_DAY = "{day} eats leftovers (its need leftovers event), so it has no side of its own."
NOT_A_SIDE = "side is not one of the preferred sides of {recipe}."
ACTIVE_PLAN = "The household already has an active plan, until {last_day}."
NOT_A_MAIN = "recipeId is not one of the household's main recipes."
NOT_COOKING_DAY = "{day} has a no dinner or need leftovers event, so its dinner changes only through that event."
BAD_PROTEIN = "protein is an ingredient's id, or none."
WITHOUT_PROTEIN = "none"


def _slot_rule(reason: SlotReason) -> dict:
    match reason:
        case LimitedTimeReason(max_minutes=minutes):
            return {"rule": "limitedTime", "maxMinutes": minutes}
        case WeekdayTimeReason(max_minutes=minutes):
            return {"rule": "weekdayTime", "maxMinutes": minutes}
        case SpecialReason(tag=tag):
            return {"rule": "special", "tag": tag}
        case ProteinGapReason(ingredient_ids=ids):
            return {"rule": "proteinGap", "ingredientIds": list(ids)}
        case ProteinFamilyGapReason(protein_family_ids=ids):
            return {"rule": "proteinFamilyGap", "proteinFamilyIds": list(ids)}
        case RecipeGapReason():
            return {"rule": "recipeGap"}


def _candidate(recipe: StoredRecipe, families: dict[UUID, UUID]) -> Candidate:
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
    )


def _side_json(side: PreferredSideFields | None) -> dict | None:
    match side:
        case IngredientSideFields(ingredient_id=ingredient_id):
            return {"kind": "ingredient", "ingredientId": ingredient_id}
        case RecipeSideFields(recipe_id=recipe_id):
            return {"kind": "recipe", "recipeId": recipe_id}
        case None:
            return None


def _side_fields(side: IngredientSide | RecipeSide | None) -> PreferredSideFields | None:
    match side:
        case IngredientSide():
            return IngredientSideFields(ingredient_id=side.ingredient_id)
        case RecipeSide():
            return RecipeSideFields(recipe_id=side.recipe_id)
        case None:
            return None


def _candidate_rule(reason: CandidateReason) -> dict:
    match reason:
        case MissingTagReason(tag=tag):
            return {"rule": "missingTag", "tag": tag}
        case SpecialRecipeReason(tags=tags):
            return {"rule": "specialRecipe", "tags": list(tags)}
        case _:
            return _slot_rule(reason)


def _rules(settings: StoredSettings) -> Rules:
    return Rules(
        max_cooking_minutes=settings.max_cooking_minutes,
        protein_gap_days=settings.protein_gap_days,
        protein_family_gap_days=settings.protein_family_gap_days,
        recipe_gap_days=settings.recipe_gap_days,
    )


def _planned_as(day: date, recipe_id: UUID, recipe: Candidate | None) -> Planned:
    if recipe is None:
        return Planned(day=day, recipe_id=recipe_id)
    return Planned(day=day, recipe_id=recipe_id, protein_id=recipe.protein_id, family_id=recipe.family_id)


@dataclass(frozen=True)
class _ProteinFilter:
    """Keep the recipes with this main protein, or with none (None)."""

    protein_id: UUID | None


def _protein_filter(protein: str | None) -> _ProteinFilter | None:
    """The `protein` query parameter: an ingredient's id, or `none`. 422 for anything else."""
    if protein is None:
        return None
    if protein == WITHOUT_PROTEIN:
        return _ProteinFilter(None)
    try:
        return _ProteinFilter(UUID(protein))
    except ValueError:
        raise unprocessable(BAD_PROTEIN) from None


def to_model(plan: StoredPlan, events: Sequence[StoredEvent]) -> Plan:
    """The plan as the API shows it. The day's events decide what each day is, as the plan is read (see `PlanDinner`):
    a no-dinner day has none, a leftovers day eats what its cooking day in this plan cooks, with that day's side, and
    a freezer day eats the meals its event still reserves, with no side. A cooking day is cooked bigger by the
    servings of every leftovers day eating from it. Only a day that cooks can be flagged No suitable option."""
    by_day: dict[date, dict[str, StoredEvent]] = defaultdict(dict)
    for event in events:
        by_day[event.day][event.kind] = event
    stored = {day.day: day for day in plan.days}

    dinners: dict[date, dict | None] = {}
    for day in plan.days:
        kinds = by_day[day.day]
        leftovers = kinds.get("needLeftovers")
        if "noDinner" in kinds:
            dinners[day.day] = None
        elif leftovers is not None and leftovers.source_day is None:
            dinners[day.day] = _freezer_dinner(leftovers)
        elif leftovers is not None:
            cooking_day = stored.get(leftovers.source_day)
            cooked = None if cooking_day is None else cooking_day.dinner
            dinners[day.day] = (
                None
                if cooked is None or day.leftovers_servings is None
                else _dinner(
                    cooked.recipe_id,
                    cooked.recipe_name,
                    day.leftovers_servings,
                    side=cooked.side,
                    leftovers_of=cooking_day.day,
                )
            )
        elif day.dinner is not None:
            dinners[day.day] = _dinner(
                day.dinner.recipe_id, day.dinner.recipe_name, day.dinner.servings, side=day.dinner.side
            )
        else:
            dinners[day.day] = None
    for dinner in list(dinners.values()):
        if dinner is not None and dinner["leftoversOf"] is not None:
            dinners[dinner["leftoversOf"]]["servings"] += dinner["servings"]

    return Plan.model_validate(
        {
            "id": plan.id,
            "firstDay": plan.first_day,
            "lastDay": plan.last_day,
            "status": plan.status,
            "days": [
                {
                    "date": day.day,
                    "dinner": dinners[day.day],
                    "noSuitableOption": None
                    if day.no_suitable_option is None or by_day[day.day].keys() & NOT_COOKING
                    else {"reasons": [_slot_rule(reason) for reason in day.no_suitable_option]},
                }
                for day in plan.days
            ],
        }
    )


NOT_COOKING = {"noDinner", "needLeftovers"}


def _dinner(
    recipe_id: UUID | None,
    recipe_name: str,
    servings: int,
    *,
    side: PreferredSideFields | None = None,
    leftovers_of: date | None = None,
) -> dict:
    return {
        "recipeId": recipe_id,
        "recipeName": recipe_name,
        "servings": servings,
        "side": _side_json(side),
        "leftoversOf": leftovers_of,
        "fromFreezer": [],
    }


def _freezer_dinner(event: StoredEvent) -> dict | None:
    """A freezer day's dinner: the meals still in the freezer, or None when they are all gone. It has no side."""
    if not event.meals:
        return None
    first = event.meals[0]
    return {
        **_dinner(first.recipe_id, first.recipe_name, sum(meal.servings for meal in event.meals)),
        "fromFreezer": [
            {"mealId": meal.id, "recipeId": meal.recipe_id, "recipeName": meal.recipe_name, "servings": meal.servings}
            for meal in event.meals
        ],
    }


@dataclass(frozen=True)
class _Setup:
    """What the planner needs from the household: its rules, default servings, each protein's family, the mains and
    each side recipe's ingredients."""

    rules: Rules
    servings: int
    families: dict[UUID, UUID]
    candidates: list[Candidate]
    side_recipes: dict[UUID, frozenset[UUID]]


class PlanService:
    def __init__(
        self,
        plan_repo: PlanRepositoryProtocol,
        recipe_repo: RecipeRepositoryProtocol,
        settings_repo: SettingsRepositoryProtocol,
        ingredient_repo: IngredientRepositoryProtocol,
        freezer_pack_repo: FreezerPackRepositoryProtocol,
        event_repo: EventRepositoryProtocol,
        random: Random | None = None,
        *,
        calendar_sync: CalendarSyncTriggerProtocol | None = None,
    ) -> None:
        self._plans = plan_repo
        self._recipes = recipe_repo
        self._settings = settings_repo
        self._ingredients = ingredient_repo
        self._packs = freezer_pack_repo
        self._events = event_repo
        self._random = random or Random()
        # Every change to the active plan's days wakes the calendar sync (#82), which writes their entries.
        self._calendar_sync = calendar_sync or NoCalendarSync()

    async def current(self, household: Household) -> CurrentPlans:
        today = await self._plans.today()
        active = await self._plans.find_current(household.id, ACTIVE, today)
        draft = await self._plans.find_current(household.id, DRAFT, today)
        return CurrentPlans(
            active=None if active is None else await self._model(household.id, active),
            draft=None if draft is None else await self._model(household.id, draft),
        )

    async def suggest_length(self, household: Household) -> PlanLengthSuggestion:
        """How many dinners the protein in the freezer covers at the default servings, and a plan length from it."""
        settings = await self._settings.get(household.id) or DEFAULT_SETTINGS
        # TODO(#68): once plans claim packs, leave out the packs the active plan's dinners from today on claim (the
        # contract's PlanLengthSuggestion says so). The draft's claims still count, since a new plan replaces it.
        totals = await self._packs.protein_totals(household.id)
        if not totals:
            return PlanLengthSuggestion(days=None, freezerDinners=0)
        per_serving = amounts_per_serving(await self._recipes.list_for_household(household.id))
        dinners = freezer_dinners(totals, per_serving, servings=settings.default_servings)
        return PlanLengthSuggestion(days=suggested_days(dinners), freezerDinners=dinners)

    async def create(self, household: Household, body: PlanInput) -> Plan:
        """A draft with the planner's proposal for the period, replacing the household's draft."""
        today = await self._plans.today()
        if body.first_day < today:
            raise unprocessable(f"firstDay is before today ({today.isoformat()}).")
        if body.last_day < body.first_day:
            raise unprocessable("lastDay is before firstDay.")
        if (body.last_day - body.first_day).days + 1 > MAX_PLAN_DAYS:
            raise unprocessable(f"A plan has at most {MAX_PLAN_DAYS} days.")

        await self._plans.lock_plans(household.id)
        await self._refuse_while_active(household, today)
        setup = await self._setup(household.id)
        events = await self._events.list_between(household.id, body.first_day, body.last_day)
        history = await self._history(household.id, body.first_day, setup)
        days = propose(
            event_rules(days_of(body.first_day, body.last_day), setup.rules, events),
            setup.candidates,
            rules=setup.rules,
            history=history,
            servings=setup.servings,
            random=self._random,
        )
        days = pick_sides(days, setup.candidates, side_recipes=setup.side_recipes, random=self._random)
        plan = await self._plans.replace_draft(household.id, body.first_day, body.last_day, days)
        return to_model(plan, events)

    async def confirm(self, household: Household, plan_id: UUID) -> Plan:
        """Make the draft the household's active plan."""
        today = await self._plans.today()
        await self._plans.lock_plans(household.id)
        plan = await self._plans.get(household.id, plan_id)
        if plan is None:
            raise not_found(NOT_FOUND)
        if plan.status != DRAFT:
            raise conflict(
                "Only a draft can be confirmed, and this plan is already active.", code=ProblemCode.PLAN_NOT_DRAFT
            )
        if plan.last_day < today:
            raise unprocessable(f"The draft's last day ({plan.last_day.isoformat()}) has passed.")
        await self._refuse_while_active(household, today)
        plan = await self._plans.activate(household.id, plan_id)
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
        self._calendar_sync.wake(household.id)

    async def repropose(self, household_id: str, dates: Collection[date]) -> None:
        """Propose these days again in the household's draft and active plan, where they are in the plan from today
        on, after their events changed. Every other day keeps its dinner and its side. The caller holds `lock_plans`."""
        today = await self._plans.today()
        targets: list[tuple[StoredPlan, list[date]]] = []
        for status in (DRAFT, ACTIVE):
            plan = await self._plans.find_current(household_id, status, today)
            if plan is None:
                continue
            touched = sorted({day for day in dates if day >= today and plan.first_day <= day <= plan.last_day})
            if touched:
                targets.append((plan, touched))
        if not targets:
            return
        # The recipes are locked FOR KEY SHARE before any day is written, as `create` does, so a recipe delete can't
        # deadlock with it.
        setup = await self._setup(household_id)
        for plan, touched in targets:
            events = await self._events.list_between(household_id, plan.first_day, plan.last_day)
            history = await self._history(household_id, plan.first_day, setup)
            kept = [day for day in plan.days if day.day not in touched]
            proposed = propose(
                event_rules(touched, setup.rules, events),
                setup.candidates,
                rules=setup.rules,
                history=history,
                servings=setup.servings,
                random=self._random,
                kept=[
                    await self._planned(household_id, day.dinner.recipe_id, day.day, setup)
                    for day in kept
                    if day.dinner is not None and day.dinner.recipe_id is not None
                ],
            )
            with_sides = pick_sides(
                sorted([*kept, *proposed], key=lambda day: day.day),
                setup.candidates,
                side_recipes=setup.side_recipes,
                random=self._random,
                only=touched,
            )
            await self._plans.save_days(household_id, plan.id, [day for day in with_sides if day.day in touched])

    async def _model(self, household_id: str, plan: StoredPlan) -> Plan:
        return to_model(plan, await self._events.list_between(household_id, plan.first_day, plan.last_day))

    async def _setup(self, household_id: str) -> _Setup:
        """What the planner needs from the household. The mains and side recipes are locked FOR KEY SHARE."""
        settings = await self._settings.get(household_id) or DEFAULT_SETTINGS
        families = await self._ingredients.protein_families(household_id)
        return _Setup(
            rules=_rules(settings),
            servings=settings.default_servings,
            families=families,
            candidates=[_candidate(recipe, families) for recipe in await self._recipes.list_for_planning(household_id)],
            side_recipes={
                recipe.id: frozenset(line.ingredient_id for line in recipe.lines)
                for recipe in await self._recipes.list_sides_for_planning(household_id)
            },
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

    async def set_side(self, household: Household, plan_id: UUID, day: date, body: PlanDaySideInput) -> Plan:
        """Change a day's side to another of its recipe's preferred sides, or remove it (None).

        On the draft and the active plan, on a day from today on with a dinner. Locks, in this order: the household's
        plans, the dinner's recipe FOR SHARE (so its sides can't change and it can't be deleted), then the side's
        ingredient or side recipe FOR SHARE (so it can't be deleted or made a main), before the plan day is written.
        Referenced rows before the referencing one, as a delete's foreign key check takes them.
        """
        today = await self._plans.today()
        await self._plans.lock_plans(household.id)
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
        if day < today:
            raise unprocessable(PAST_DAY.format(day=day.isoformat(), today=today.isoformat()))
        on_day = await self._events.list_between(household.id, day, day)
        if any(event.kind == "needLeftovers" for event in on_day):
            raise unprocessable(LEFTOVERS_DAY.format(day=day.isoformat()))
        dinner = planned.dinner
        if dinner is None or dinner.recipe_id is None:
            raise unprocessable(NO_DINNER.format(day=day.isoformat()))
        # A recipe deleted since the plan was read has emptied the day (RecipeService.delete), and the recipe can't be
        # deleted once it is locked here.
        if await self._recipes.get_locked(household.id, dinner.recipe_id, for_change=False) is None:
            raise unprocessable(NO_DINNER.format(day=day.isoformat()))
        side = _side_fields(body.side)
        if side is not None:
            await self._lock_side(household, side, dinner.recipe_name)
            recipe = await self._recipes.get(household.id, dinner.recipe_id)
            if recipe is None or side not in recipe.sides:
                raise unprocessable(NOT_A_SIDE.format(recipe=dinner.recipe_name))
        if side != dinner.side:
            await self._plans.set_side(household.id, plan_id, day, side)
            self._calendar_sync.wake(household.id)
        stored = await self._plans.get(household.id, plan_id)
        if stored is None:
            raise AssertionError("The plan is gone, although the household's plans were locked.")
        return await self._model(household.id, stored)

    async def _lock_side(self, household: Household, side: PreferredSideFields, recipe_name: str) -> None:
        """Lock the side's ingredient or side recipe FOR SHARE. 422 when the household has none with that id."""
        if not await self._side_locked(household, side):
            raise unprocessable(NOT_A_SIDE.format(recipe=recipe_name))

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
        """Every main with the rules it would break on the day, fewest first, then by name A–Ö.

        The day's rules come from the settings and its events, as the planner's do, and the gaps count the cooking
        days on both sides (`cooking_days_around`), not the day itself. `protein` keeps the mains with that main
        protein (an ingredient's id), or those without one (`none`). It only reads, and locks nothing.
        """
        wanted = _protein_filter(protein)
        plan, _ = await self._plan_day(household, plan_id, day)
        rules = _rules(await self._settings.get(household.id) or DEFAULT_SETTINGS)
        families = await self._ingredients.protein_families(household.id)
        # Sorted by name A–Ö, and the ranking keeps that order among recipes that break equally many rules.
        stored = await self._recipes.list_for_household(household.id)
        by_id = {recipe.id: _candidate(recipe, families) for recipe in stored}
        mains = [by_id[recipe.id] for recipe in stored if not recipe.is_side]
        if wanted is not None:
            mains = [recipe for recipe in mains if recipe.protein_id == wanted.protein_id]
        [day_rules] = event_rules([day], rules, await self._events.list_between(household.id, day, day))
        reach = timedelta(days=rules.longest_gap)
        cooking = await self._plans.cooking_days_around(household.id, plan, day - reach, day + reach)
        # A recipe planned as a main, and a side since, still counts with its protein.
        nearby = nearby_of(day, (_planned_as(other, recipe_id, by_id.get(recipe_id)) for other, recipe_id in cooking))
        return [
            SlotCandidate.model_validate(
                {"recipeId": recipe.id, "brokenRules": [_candidate_rule(reason) for reason in broken]}
            )
            for recipe, broken in rank(mains, day_rules, rules=rules, nearby=nearby)
        ]

    async def set_dinner(self, household: Household, plan_id: UUID, day: date, body: PlanDayDinnerInput) -> Plan:
        """Place a main on a day from today on, in the draft or the active plan, whatever rules it breaks.

        The dinner gets the day's own servings (its more-servings event's, or the default) and a new side, and the
        day loses its No suitable option flag. A leftovers day eating from it follows, as the plan is read. Placing
        the recipe the day already has changes nothing. Locks, in this order, as `set_side` takes them: the
        household's plans, the recipe FOR SHARE (so it can't be deleted, made a side or lose its sides), then the
        picked side's ingredient or side recipe FOR SHARE, before the plan day is written.
        """
        today = await self._plans.today()
        await self._plans.lock_plans(household.id)
        plan, planned = await self._plan_day(household, plan_id, day)
        if day < today:
            raise unprocessable(PAST_DAY.format(day=day.isoformat(), today=today.isoformat()))
        events = await self._events.list_between(household.id, day, day)
        if any(event.kind in NOT_COOKING for event in events):
            raise unprocessable(NOT_COOKING_DAY.format(day=day.isoformat()))
        locked = await self._recipes.get_locked(household.id, body.recipe_id, for_change=False)
        if locked is None or locked.is_side:
            raise unprocessable(NOT_A_MAIN)
        if planned.dinner is not None and planned.dinner.recipe_id == body.recipe_id:
            return await self._model(household.id, plan)
        settings = await self._settings.get(household.id) or DEFAULT_SETTINGS
        [day_rules] = event_rules([day], _rules(settings), events)
        stored = await self._recipes.list_for_household(household.id)
        recipe = next((recipe for recipe in stored if recipe.id == body.recipe_id), None)
        if recipe is None:
            raise AssertionError("The recipe is gone, although it was locked.")
        dinner = PlanDinnerFields(
            recipe_id=recipe.id, recipe_name=recipe.name, servings=day_rules.servings or settings.default_servings
        )
        placed = await self._with_new_side(
            household,
            plan,
            PlanDayFields(day=day, dinner=dinner),
            stored,
            await self._ingredients.protein_families(household.id),
        )
        await self._plans.save_days(household.id, plan_id, [placed])
        self._calendar_sync.wake(household.id)
        saved = await self._plans.get(household.id, plan_id)
        if saved is None:
            raise AssertionError("The plan is gone, although the household's plans were locked.")
        return await self._model(household.id, saved)

    async def _with_new_side(
        self,
        household: Household,
        plan: StoredPlan,
        placed: PlanDayFields,
        recipes: Sequence[StoredRecipe],
        families: dict[UUID, UUID],
    ) -> PlanDayFields:
        """The placed day with a side picked as the planner picks one (`pick_sides`), the plan's other days, with their
        recipes and sides, being what the plan already needs. A side recipe deleted since it was read is no longer a
        side: the dinner goes without one."""
        days = [placed if other.day == placed.day else other for other in plan.days]
        [picked] = [
            day
            for day in pick_sides(
                days,
                [_candidate(recipe, families) for recipe in recipes],
                side_recipes={recipe.id: frozenset(line.ingredient_id for line in recipe.lines) for recipe in recipes},
                random=self._random,
                only=[placed.day],
            )
            if day.day == placed.day
        ]
        side = None if picked.dinner is None else picked.dinner.side
        if side is None or await self._side_locked(household, side):
            return picked
        return placed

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

    async def _refuse_while_active(self, household: Household, today: date) -> None:
        # TODO(#84): a new plan merges into the active one instead.
        active = await self._plans.find_current(household.id, ACTIVE, today)
        if active is not None:
            raise conflict(ACTIVE_PLAN.format(last_day=active.last_day.isoformat()), code=ProblemCode.PLAN_ACTIVE)
