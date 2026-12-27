"""What a plan says the household can change by hand (#414, #430), against the endpoints that make the change:
`swapDates` against `swapPlanDays`, and `replacements` and `canBeLeftovers` against `setPlanDaySides`. Real auth and
mocked repositories, so a call changes nothing and every choice can be tried on the same plan. Today is 14 December
2026."""

import uuid
from collections import Counter
from collections.abc import Iterator
from datetime import date, timedelta
from random import Random
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.repositories.protocols import (
    DaySide,
    EventMeal,
    IngredientSideFields,
    MainSide,
    PlanDayFields,
    PlanDinnerFields,
    PreferredSideFields,
    RecipeSideFields,
    StoredEvent,
    StoredPlan,
    StoredRecipe,
)
from tests.unit.routers.test_plans_router import PLAN_ID

TODAY = date(2026, 12, 14)
DAYS = [TODAY + timedelta(days=offset) for offset in range(-2, 5)]

SLAW, SOUP, GRATIN, MASH, SALAD = (RecipeSideFields(uuid.UUID(int=n)) for n in range(1, 6))
CUCUMBER, BREAD = (IngredientSideFields(uuid.UUID(int=n)) for n in range(6, 8))
# Each side recipe's minutes, and whether it is leftover friendly.
SIDE_RECIPES = {SLAW: (15, True), SOUP: (0, True), GRATIN: (50, True), MASH: (30, False), SALAD: (0, False)}
ALL_SIDES = [*SIDE_RECIPES, CUCUMBER, BREAD]


def _recipe(recipe_id: uuid.UUID, minutes: int, *sides: MainSide, is_side=False, friendly=True) -> StoredRecipe:
    return StoredRecipe(
        id=recipe_id,
        name=f"Rätt {recipe_id.int}",
        servings=4,
        cooking_minutes=minutes,
        lines=(),
        instructions=None,
        source_url=None,
        leftover_friendly=friendly,
        freezable=True,
        special_tags=(),
        main_protein_ingredient_id=None,
        emoji=None,
        favourite=False,
        is_side=is_side,
        sides=sides,
        protein_ingredient_ids=(),
    )


SIDES = [
    _recipe(side.recipe_id, minutes, is_side=True, friendly=friendly)
    for side, (minutes, friendly) in SIDE_RECIPES.items()
]


def _event(day: date, kind: str = "noCooking", **fields) -> StoredEvent:
    return StoredEvent(id=uuid.uuid4(), day=day, kind=kind, note=None, **fields)


def _cooking(day: date, recipe: StoredRecipe, *sides: PreferredSideFields) -> PlanDayFields:
    return PlanDayFields(day=day, dinner=PlanDinnerFields(recipe.id, recipe.name, servings=4, sides=sides))


def _eating(day: date, recipe: StoredRecipe, *sides: DaySide, **fields) -> PlanDayFields:
    return PlanDayFields(day=day, dinner=None, sides=sides, sides_recipe_id=recipe.id, **fields)


def _json(side: PreferredSideFields) -> dict:
    if isinstance(side, RecipeSideFields):
        return {"kind": "recipe", "recipeId": str(side.recipe_id)}
    return {"kind": "ingredient", "ingredientId": str(side.ingredient_id)}


def _key(side: dict) -> dict:
    return {key: side[key] for key in ("kind", "recipeId", "ingredientId") if key in side}


class Plans:
    """The API with one stored plan, its events and its recipes."""

    def __init__(self, client, headers, plans: MagicMock, recipes: MagicMock, events: MagicMock, ingredients) -> None:
        self.client, self.headers = client, headers
        self.plans, self.recipes, self.events, self.ingredients = plans, recipes, events, ingredients
        recipes.get_locked.side_effect = lambda household_id, recipe_id, *, for_change: MagicMock(is_side=False)
        ingredients.get_locked.side_effect = lambda household_id, ingredient_id, *, for_change: MagicMock()

    def store(self, days, mains, events=(), *, status="active", outside=(), outside_status="hand") -> None:
        """`outside` is days that aren't in the plan: hand-added ones, or the active plan's when this one is a draft."""
        plan = StoredPlan(id=PLAN_ID, status=status, first_day=days[0].day, last_day=days[-1].day, days=tuple(days))
        stored = [*mains, *SIDES]
        other = None
        if outside:
            first, last = outside[0].day, outside[-1].day
            other = StoredPlan(uuid.uuid4(), outside_status, first_day=first, last_day=last, days=tuple(outside))
        plans = {status: plan} | ({} if other is None else {outside_status: other})
        self.plans.get.return_value = plan if status != "hand" else None
        self.plans.planned_days_between.return_value = [plans[kind] for kind in ("active", "hand") if kind in plans]
        self.plans.find_current.side_effect = lambda household_id, wanted, today: plans.get(wanted)
        self.plans.get_hand.return_value = plans.get("hand")
        self.recipes.list_for_household.return_value = stored
        self.recipes.get.side_effect = lambda household_id, recipe_id: next(r for r in stored if r.id == recipe_id)
        self.events.list_between.side_effect = lambda household_id, first, last: [
            event for event in events if first <= event.day <= last
        ]

    def current(self, status="active") -> list[dict]:
        resp = self.client.get("/api/v1/plans/current", headers=self.headers)
        assert resp.status_code == 200, resp.text
        return resp.json()[status]["days"]

    def swap(self, first: str, second: str) -> int:
        body = {"from": first, "to": second}
        return self.client.post(f"/api/v1/plans/{PLAN_ID}/swap", json=body, headers=self.headers).status_code

    def set_sides(self, day: str, sides: list[dict]) -> int:
        path = f"/api/v1/plans/{PLAN_ID}/days/{day}/sides"
        return self.client.put(path, json={"sides": sides}, headers=self.headers).status_code

    def stored_leftovers(self, side: PreferredSideFields) -> bool:
        """Whether the last `set_sides` stored the side as leftovers. A cooking day's sides never are."""
        if self.plans.set_day_sides.await_args is None:
            return False
        return next(kept.leftovers for kept in self.plans.set_day_sides.await_args.args[4] if kept.side == side)


@pytest.fixture
def api(
    client,
    local_auth_header,
    mock_plan_repository,
    mock_recipe_repository,
    mock_event_repository,
    mock_ingredient_repository,
) -> Plans:
    return Plans(
        client,
        local_auth_header,
        mock_plan_repository,
        mock_recipe_repository,
        mock_event_repository,
        mock_ingredient_repository,
    )


# ───────── Every choice, on random plans ─────────


def _random_plan(random: Random) -> tuple[list[PlanDayFields], list[StoredRecipe], list[StoredEvent]]:
    """A plan with every kind of day, most of them without cooking: days that cook, that eat an earlier day's leftovers
    or ready-made meals (by the planner or an event) and empty ones. Its days have any of their recipe's sides."""
    mains = []
    for number in range(100, 104):
        sides = [
            MainSide(side, always=random.random() < 0.4) for side in random.sample(ALL_SIDES, random.randint(2, 7))
        ]
        mains.append(_recipe(uuid.UUID(int=number), random.choice([0, 0, 40]), *sides))

    def some_of(recipe: StoredRecipe, share: float) -> list[PreferredSideFields]:
        """A `share` of its sides, and mostly at most one varied one, as a dinner has them."""
        chosen = [side for side in recipe.sides if random.random() < share]
        varied = [side for side in chosen if not side.always]
        dropped = varied[1:] if random.random() < 0.7 else []
        return [side.side for side in chosen if side not in dropped]

    days: list[PlanDayFields] = []
    events: list[StoredEvent] = []
    cooked: dict[date, StoredRecipe] = {}
    for day in DAYS:
        recipe = random.choice(mains)
        kind = random.choice([*["cook"] * 5, *["leftovers"] * 5, "meals", "empty", "noDinner"])
        source = random.choice(sorted(cooked)) if cooked else None
        by_event = random.random() < 0.5
        if kind == "leftovers" and source is not None:
            recipe = cooked[source]
            made = next(other.dinner.sides for other in days if other.day == source)
            sides = [DaySide(side, leftovers=side in made and random.random() < 0.3) for side in some_of(recipe, 0.5)]
            fields = {"leftovers_servings": 4} | ({} if by_event else {"leftovers_of": source})
            days.append(_eating(day, recipe, *sides, **fields))
            if by_event:
                events.append(_event(day, "needLeftovers", source_day=source))
        elif kind == "meals":
            meals = (EventMeal(uuid.uuid4(), recipe.id, recipe.name, 4),)
            days.append(_eating(day, recipe, *map(DaySide, some_of(recipe, 0.6)), meals=() if by_event else meals))
            if by_event:
                events.append(_event(day, "needLeftovers", meal_ids=(meals[0].id,), meals=meals))
        elif kind == "cook":
            cooked[day] = recipe
            days.append(_cooking(day, recipe, *some_of(recipe, 0.9)))
        else:
            days.append(PlanDayFields(day=day, dinner=None))
            if kind == "noDinner":
                events.append(_event(day, "noDinner"))
        if kind != "noDinner" and random.random() < 0.6:
            events.append(_event(day))
    return days, mains, events


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("status", ["active", "draft"])
def test_swap_dates_are_exactly_the_days_a_swap_accepts(api, seed, status):
    seen: Counter[int] = Counter()
    random = Random(f"{status} {seed}")
    for _ in range(3):
        api.store(*_random_plan(random), status=status)
        days = api.current(status)
        dates = [day["date"] for day in days]
        for day in days:
            answers = {to: api.swap(day["date"], to) for to in dates}
            seen.update(answers.values())
            assert day["swapDates"] == [to for to, code in answers.items() if code == 200], day
    assert set(seen) <= {200, 422}


def _flagged(days: list[dict]) -> Iterator[tuple[dict, dict]]:
    for day in days:
        for rule in day["brokenRules"]:
            for side in rule["sides"] if rule["rule"] == "noCooking" else ():
                yield day, side


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("status", ["active", "draft"])
def test_the_ways_out_are_exactly_the_sides_that_are_accepted_and_solve_it(api, seed, status):
    random = Random(f"{status} {seed}")
    for _ in range(5):
        api.store(*_random_plan(random), status=status)
        for day, flagged in _flagged(api.current(status)):
            side = {"kind": "recipe", "recipeId": flagged["recipeId"]}
            others = [other for other in day["dinner"]["sides"] if _key(other) != side]
            solving = []
            for option in ALL_SIDES:
                api.plans.set_day_sides.reset_mock()
                # Without `leftovers`, the backend says how the side starts on the day.
                if api.set_sides(day["date"], [*others, _json(option)]) != 200 or _json(option) == side:
                    continue
                leftovers = api.stored_leftovers(option)
                if leftovers or SIDE_RECIPES.get(option, (0,))[0] == 0:
                    solving.append({**_json(option), "leftovers": leftovers})

            listed = flagged["replacements"]
            assert sorted(listed, key=str) == sorted(solving, key=str), (day, flagged)
            # Each is accepted as it is listed.
            assert all(api.set_sides(day["date"], [*others, option]) == 200 for option in listed)
            as_leftovers = api.set_sides(day["date"], [*others, {**side, "leftovers": True}]) == 200
            assert flagged["canBeLeftovers"] == as_leftovers, (day, flagged)


def _as_leftovers(api: Plans, day: dict) -> list[bool]:
    """Whether `setPlanDaySides` takes each of the day's sides as leftovers, with the others as they are."""
    sides = day["dinner"]["sides"]
    changed = [[*sides[:n], {**side, "leftovers": True}, *sides[n + 1 :]] for n, side in enumerate(sides)]
    codes = [api.set_sides(day["date"], choice) for choice in changed]
    assert set(codes) <= {200, 422}
    return [code == 200 for code in codes]


# Where a leftovers day's cooking day can be: in the plan, or outside it too.
PLACES = [("active", None), ("draft", None), ("active", "hand"), ("draft", "hand"), ("draft", "active")]


def _store_split(api: Plans, random: Random, status: str, outside_status: str | None) -> None:
    """Store a random plan, with its days before today outside it when `outside_status` says whose they are."""
    days, mains, events = _random_plan(random)
    split = 0 if outside_status is None else 2
    api.store(days[split:], mains, events, status=status, outside=days[:split], outside_status=outside_status or "hand")


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize(("status", "outside_status"), PLACES)
def test_a_side_can_be_leftovers_exactly_when_it_is_accepted_as_leftovers(api, seed, status, outside_status):
    random = Random(f"{status} {outside_status} {seed}")
    for _ in range(5):
        _store_split(api, random, status, outside_status)
        for day in api.current(status):
            if day["dinner"] is None:
                continue
            sides = day["dinner"]["sides"]
            assert [side["canBeLeftovers"] for side in sides] == _as_leftovers(api, day), day
            # The rule for days without cooking says the same about the same side.
            in_dinner = {side.get("recipeId"): side["canBeLeftovers"] for side in sides}
            for _, flagged in _flagged([day]):
                assert flagged["canBeLeftovers"] == in_dinner[flagged["recipeId"]], (day, flagged)


@pytest.mark.parametrize(("status", "outside_status"), PLACES)
def test_the_random_leftovers_days_have_every_answer(api, status, outside_status):
    """What the test above compares, on leftovers days that can change: both answers for a side the day makes, and
    sides that are leftovers already. With days outside the plan, only the days that eat from those are counted."""
    seen: Counter[tuple[bool, bool]] = Counter()
    for seed in range(60):
        _store_split(api, Random(seed), status, outside_status)
        days = api.current(status)
        inside = {day["date"] for day in days}
        for day in days:
            source = day["dinner"] and day["dinner"]["leftoversOf"]
            if source and day["date"] >= TODAY.isoformat() and (outside_status is None or source not in inside):
                seen.update((side["leftovers"], side["canBeLeftovers"]) for side in day["dinner"]["sides"])
    assert seen.keys() == {(False, False), (False, True), (True, True)}
    assert min(seen.values()) >= 5, seen


def test_the_random_plans_have_every_answer(api):
    """What the first two tests above compare: enough of both answers for each list, on days that can change."""
    seen: Counter[str] = Counter()
    for seed in range(40):
        api.store(*_random_plan(Random(seed)))
        days = api.current()
        for day in days:
            if day["date"] >= TODAY.isoformat() and day["dinner"] is not None:
                missing = len(days) - 1 - len(day["swapDates"])
                seen.update({"swap": len(day["swapDates"]), "no swap": missing})
        for day, flagged in _flagged(days):
            if day["date"] >= TODAY.isoformat():
                seen[f"leftovers {flagged['canBeLeftovers']}"] += 1
                seen["replacements" if flagged["replacements"] else "nothing"] += 1
                seen.update(f"replaced by leftovers {side['leftovers']}" for side in flagged["replacements"])
    assert min(seen.values()) >= 10, seen
    assert len(seen) == 8, seen


# ───────── Examples ─────────

YESTERDAY, MONDAY, TUESDAY, WEDNESDAY = (TODAY + timedelta(days=offset) for offset in (-1, 0, 1, 2))
STEW, TOAST = uuid.UUID(int=200), uuid.UUID(int=201)


def _ways(days: list[dict], day: date) -> dict[str, tuple[list[dict], bool]]:
    """Each side in the day's rule by its recipe, with its replacements and whether it can be leftovers."""
    return {
        flagged["recipeId"]: (flagged["replacements"], flagged["canBeLeftovers"])
        for shown, flagged in _flagged(days)
        if shown["date"] == day.isoformat()
    }


def _leftovers_day(day: date, *varied: PreferredSideFields) -> tuple[list[PlanDayFields], list[StoredRecipe]]:
    """A stew cooked the day before with mash, gratin and coleslaw, and the day that eats it with mash made that day."""
    others = [MainSide(side, always=False) for side in (SLAW, SALAD, CUCUMBER)]
    stew = _recipe(STEW, 40, *others, MainSide(MASH, always=True), MainSide(GRATIN, always=True))
    before = day - timedelta(days=1)
    eats = _eating(day, stew, DaySide(MASH), *map(DaySide, varied), leftovers_of=before, leftovers_servings=4)
    return [_cooking(before, stew, MASH, GRATIN, SLAW), eats], [stew]


def test_replacements_come_in_the_dinners_order_and_say_what_is_leftovers(api):
    days, mains = _leftovers_day(TUESDAY)
    api.store(days, mains, [_event(TUESDAY)])

    leftovers = [{**_json(side), "leftovers": True} for side in (GRATIN, SLAW)]
    made = [{**_json(side), "leftovers": False} for side in (SALAD, CUCUMBER)]
    assert _ways(api.current(), TUESDAY) == {str(MASH.recipe_id): ([*leftovers, *made], True)}


def test_a_varied_side_replaces_only_the_varied_one(api):
    days, mains = _leftovers_day(TUESDAY, SLAW)
    api.store(days, mains, [_event(TUESDAY)])

    gratin = {**_json(GRATIN), "leftovers": True}
    others = [{**_json(side), "leftovers": False} for side in (SALAD, CUCUMBER)]
    assert _ways(api.current(), TUESDAY) == {
        str(MASH.recipe_id): ([gratin], True),
        str(SLAW.recipe_id): ([gratin, *others], True),
    }


def test_nothing_is_listed_for_a_day_before_today(api):
    days, mains = _leftovers_day(YESTERDAY, SLAW)
    toast = _recipe(TOAST, 0)
    api.store([*days, _cooking(MONDAY, toast), _cooking(TUESDAY, toast)], [*mains, toast], [_event(YESTERDAY)])

    shown = api.current()

    assert _ways(shown, YESTERDAY) == dict.fromkeys(map(str, (MASH.recipe_id, SLAW.recipe_id)), ([], False))
    assert [day["swapDates"] for day in shown] == [[], [], [TUESDAY.isoformat()], [MONDAY.isoformat()]]


def test_a_hand_added_day_lists_nothing_since_it_is_in_no_plan(api):
    toast = _recipe(TOAST, 0, MainSide(MASH, always=True), MainSide(SALAD, always=False))
    days = [_cooking(MONDAY, toast, MASH), _cooking(WEDNESDAY, toast, MASH)]
    api.store(days, [toast], [_event(MONDAY)], status="hand")
    path = f"/api/v1/plans/days?from={MONDAY.isoformat()}&to={WEDNESDAY.isoformat()}"

    shown = api.client.get(path, headers=api.headers).json()

    assert _ways(shown, MONDAY) == {str(MASH.recipe_id): ([], False)}
    assert [day["swapDates"] for day in shown] == [[], []]


def _can_be_leftovers(day: dict) -> dict[str, bool]:
    sides = day["dinner"]["sides"]
    return {side.get("recipeId") or side["ingredientId"]: side["canBeLeftovers"] for side in sides}


def test_an_ordinary_leftovers_day_says_which_sides_can_be_leftovers(api):
    # Mash isn't leftover friendly, and the household can still choose it. The day before didn't make the cucumber.
    days, mains = _leftovers_day(TUESDAY, CUCUMBER)
    api.store(days, mains)

    monday, tuesday = api.current()

    assert _can_be_leftovers(monday) == {str(side.recipe_id): False for side in (MASH, GRATIN, SLAW)}
    assert _can_be_leftovers(tuesday) == {str(MASH.recipe_id): True, str(CUCUMBER.ingredient_id): False}


def test_no_side_can_be_leftovers_on_a_freezer_day_or_a_day_that_cant_change(api):
    past, mains = _leftovers_day(YESTERDAY)
    meals = (EventMeal(uuid.uuid4(), STEW, "Gryta", 4),)
    api.store([*past, _eating(MONDAY, mains[0], DaySide(MASH), meals=meals)], mains)
    assert [_can_be_leftovers(day)[str(MASH.recipe_id)] for day in api.current()] == [False] * 3

    # A hand-added day is in no plan, so `setPlanDaySides` can't reach it.
    api.store([_cooking(MONDAY, mains[0], MASH)], mains, status="hand")
    path = f"/api/v1/plans/days?from={MONDAY.isoformat()}&to={MONDAY.isoformat()}"
    [shown] = api.client.get(path, headers=api.headers).json()
    assert _can_be_leftovers(shown) == {str(MASH.recipe_id): False}


def test_a_dinner_that_needs_cooking_cant_reach_a_day_without_cooking_from_either_side(api):
    stew = _recipe(STEW, 40)
    toast = _recipe(TOAST, 0, MainSide(MASH, always=False), MainSide(SALAD, always=False))
    days = [_cooking(MONDAY, stew), _cooking(TUESDAY, toast, SALAD), _cooking(WEDNESDAY, toast, MASH)]
    api.store(days, [stew, toast], [_event(TUESDAY)])

    monday, tuesday, wednesday = (day.isoformat() for day in (MONDAY, TUESDAY, WEDNESDAY))
    # Wednesday's mash needs cooking, but Tuesday gets the salad instead.
    assert [day["swapDates"] for day in api.current()] == [[wednesday], [wednesday], [monday, tuesday]]


def test_a_day_of_the_plan_says_the_same_in_the_day_list(api):
    api.store(*_random_plan(Random(3)))
    path = f"/api/v1/plans/days?from={DAYS[0].isoformat()}&to={DAYS[-1].isoformat()}"
    # A part of the plan still lists the days outside the range.
    part = f"/api/v1/plans/days?from={DAYS[3].isoformat()}&to={DAYS[3].isoformat()}"

    current = api.current()

    assert any(day["swapDates"] for day in current)
    assert api.client.get(path, headers=api.headers).json() == current
    assert api.client.get(part, headers=api.headers).json() == [current[3]]


def test_a_longer_plan_is_read_with_the_same_number_of_queries(
    api,
    mock_settings_repository,
    mock_freezer_pack_repository,
    mock_freezer_meal_repository,
    mock_protein_family_repository,
    mock_shopping_repository,
):
    repositories = [
        *(api.plans, api.recipes, api.events, api.ingredients, mock_settings_repository, mock_freezer_pack_repository),
        *(mock_freezer_meal_repository, mock_protein_family_repository, mock_shopping_repository),
    ]
    toast = _recipe(TOAST, 0, MainSide(MASH, always=True), MainSide(SALAD, always=True))

    def queries(length: int) -> int:
        days = [MONDAY + timedelta(days=offset) for offset in range(length)]
        api.store([_cooking(day, toast, MASH) for day in days], [toast], [_event(day) for day in days])
        for repository in repositories:
            repository.reset_mock()
        shown = api.current()
        assert len(list(_flagged(shown))) == length
        assert all("canBeLeftovers" in side for day in shown for side in day["dinner"]["sides"])
        methods = [value for repository in repositories for value in vars(repository).values()]
        return sum(method.await_count for method in methods if isinstance(method, AsyncMock))

    assert queries(2) == queries(40) > 0
