"""Which of a planned dinner's sides the day has to cook (#413)."""

import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.generated.models import Plan
from app.repositories.protocols import (
    DaySide,
    EventMeal,
    IngredientSideFields,
    MainSide,
    PlanDayFields,
    PlanDinnerFields,
    RecipeSideFields,
    StoredEvent,
    StoredPlan,
    StoredRecipe,
)
from app.services.planner import SideRecipes
from app.services.plans import to_model

MONDAY = date(2026, 12, 14)
TUESDAY = MONDAY + timedelta(days=1)
JERK, SLAW, MASH, SALAD, CUCUMBER = (uuid.UUID(int=n) for n in range(1, 6))
SLAW_SIDE, MASH_SIDE, SALAD_SIDE = (RecipeSideFields(recipe_id=i) for i in (SLAW, MASH, SALAD))
CUCUMBER_SIDE = IngredientSideFields(ingredient_id=CUCUMBER)
SIDES = (SLAW_SIDE, MASH_SIDE, SALAD_SIDE, CUCUMBER_SIDE)


def _recipe(recipe_id: uuid.UUID, name: str, minutes: int, *sides: MainSide) -> StoredRecipe:
    return StoredRecipe(
        id=recipe_id,
        name=name,
        servings=3,
        cooking_minutes=minutes,
        lines=(),
        instructions=None,
        source_url=None,
        leftover_friendly=recipe_id in (JERK, SLAW),
        freezable=True,
        special_tags=(),
        main_protein_ingredient_id=None,
        emoji=None,
        favourite=False,
        is_side=not sides,
        sides=sides,
        protein_ingredient_ids=(),
    )


def _kitchen(*, slaw=15, mash=30, salad=0) -> dict[uuid.UUID, StoredRecipe]:
    sides = [MainSide(side, always=True, amount=Decimal(300) if side == CUCUMBER_SIDE else None) for side in SIDES]
    recipes = (
        _recipe(JERK, "Jerk Pork", 40, *sides),
        _recipe(SLAW, "Coleslaw", slaw),
        _recipe(MASH, "Mos", mash),
        _recipe(SALAD, "Tomatsallad", salad),
    )
    return {recipe.id: recipe for recipe in recipes}


def _cooking(day: date) -> PlanDayFields:
    return PlanDayFields(day=day, dinner=PlanDinnerFields(JERK, "Jerk Pork", servings=3, sides=SIDES))


def _eating(day: date, *leftovers: RecipeSideFields, **fields) -> PlanDayFields:
    sides = tuple(DaySide(side, leftovers=side in leftovers) for side in SIDES)
    return PlanDayFields(day=day, dinner=None, sides=sides, sides_recipe_id=JERK, **fields)


def _event(day: date, kind: str, **fields) -> StoredEvent:
    return StoredEvent(id=uuid.uuid4(), day=day, kind=kind, note=None, **fields)


def _shown(*days: PlanDayFields, events=(), recipes=None) -> Plan:
    plan = StoredPlan(uuid.uuid4(), "active", days[0].day, days[-1].day, days)
    return to_model(plan, events, recipes=_kitchen() if recipes is None else recipes)


def _needs_cooking(plan: Plan, day: date) -> list[bool | None]:
    """The day's sides in the order of SIDES: coleslaw, mash, salad and cucumber."""
    dinner = next(planned.dinner for planned in plan.days if planned.date == day)
    return [side.needs_cooking for side in dinner.sides]


def test_only_a_side_recipe_with_a_cooking_time_needs_cooking():
    side_recipes = SideRecipes.of(_kitchen(slaw=1).values())

    assert [side_recipes.needs_cooking(side) for side in SIDES] == [True, True, False, False]


@pytest.mark.parametrize("kind", [None, "moreServings", "noCooking"])
def test_a_day_that_cooks_its_dinner_cooks_the_sides_with_a_cooking_time(kind):
    events = [] if kind is None else [_event(MONDAY, kind)]

    assert _needs_cooking(_shown(_cooking(MONDAY), events=events), MONDAY) == [True, True, False, False]


@pytest.mark.parametrize("no_cooking", [False, True])
def test_a_side_eaten_as_leftovers_never_needs_cooking(no_cooking):
    events = [_event(TUESDAY, "noCooking")] if no_cooking else []

    def tuesday(*leftovers) -> list[bool | None]:
        day = _eating(TUESDAY, *leftovers, leftovers_of=MONDAY, leftovers_servings=3)
        plan = _shown(_cooking(MONDAY), day, events=events)
        # The cooking day makes them all, whoever eats them.
        assert _needs_cooking(plan, MONDAY) == [True, True, False, False]
        return _needs_cooking(plan, TUESDAY)

    assert tuesday(SLAW_SIDE) == [False, True, False, False]
    assert tuesday(SLAW_SIDE, MASH_SIDE, SALAD_SIDE) == [False, False, False, False]
    # Switched to made that day.
    assert tuesday() == [True, True, False, False]


@pytest.mark.parametrize("by_event", [False, True])
def test_a_freezer_day_cooks_its_sides(by_event):
    meals = (EventMeal(id=uuid.uuid4(), recipe_id=JERK, recipe_name="Jerk Pork", servings=3),)
    source = {"meal_ids": (meals[0].id,), "meals": meals}
    events = [_event(MONDAY, "needLeftovers", **source)] if by_event else []
    day = _eating(MONDAY) if by_event else _eating(MONDAY, meals=meals)

    assert _needs_cooking(_shown(day, events=events), MONDAY) == [True, True, False, False]


def test_it_follows_the_side_recipes_cooking_time():
    changed = _kitchen(slaw=0, mash=30, salad=5)

    assert _needs_cooking(_shown(_cooking(MONDAY), recipes=changed), MONDAY) == [False, True, True, False]
