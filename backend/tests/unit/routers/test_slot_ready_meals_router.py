"""Which ready-made meals a day can eat (`getSlotReadyMeals`, #434) against `createEvent`, which has to accept exactly
what is listed and refuse the rest for the reason given. Real auth and mocked repositories, so a call changes nothing
and every box can be tried on the same household. Today is 14 December 2026."""

import uuid
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from random import Random
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from app.repositories.protocols import PlanDayFields, ReadyMeal, StoredEvent, StoredFreezerMeal, StoredPlan
from app.services.event_checks import COMBINES
from app.services.ready_meals import ReadyStock
from app.services.settings import DEFAULT_SETTINGS
from tests.unit.routers.test_plans_router import PLAN_ID

TODAY = date(2026, 12, 14)
DAYS = [TODAY + timedelta(days=offset) for offset in range(-2, 5)]
YESTERDAY, MONDAY, TUESDAY, WEDNESDAY, THURSDAY = DAYS[1:6]
STEW, SOUP, PIE = (uuid.UUID(int=n) for n in range(1, 4))


@dataclass
class Household:
    """The boxes in recipe order and then oldest first, as the repository lists them, the events, and the days that the
    planner reserved boxes for."""

    boxes: list[StoredFreezerMeal] = field(default_factory=list)
    events: list[StoredEvent] = field(default_factory=list)
    planner: dict[uuid.UUID, date] = field(default_factory=dict)
    default_servings: int = 4

    def box(self, servings: int, recipe: uuid.UUID = STEW, *, added=date(2026, 11, 1), planned_from=None) -> uuid.UUID:
        box = StoredFreezerMeal(recipe, servings, uuid.uuid4(), planned_from or added, planned_from)
        self.boxes = sorted([*self.boxes, box], key=lambda other: (other.recipe_id, other.added_on))
        return box.id

    def event(self, day: date, kind: str, **fields) -> None:
        self.events.append(StoredEvent(id=uuid.uuid4(), day=day, kind=kind, note=None, **fields))


class Api:
    def __init__(self, client, headers, plans, events, meals, settings) -> None:
        self.client, self.headers = client, headers
        self.plans, self.events, self.meals, self.settings = plans, events, meals, settings

    def store(self, home: Household) -> None:
        days = tuple(PlanDayFields(day=day, dinner=None) for day in DAYS)
        self.plans.get.return_value = StoredPlan(PLAN_ID, "active", first_day=DAYS[0], last_day=DAYS[-1], days=days)
        self.settings.get.return_value = replace(DEFAULT_SETTINGS, default_servings=home.default_servings)
        self.events.list_between.side_effect = lambda household_id, first, last: [
            event for event in home.events if first <= event.day <= last
        ]
        self.events.reserved.side_effect = lambda household_id, ids=None: {
            meal_id: event for event in home.events for meal_id in event.meal_ids if ids is None or meal_id in ids
        }
        self.events.create = AsyncMock(
            side_effect=lambda household_id, fields: StoredEvent(id=uuid.uuid4(), **vars(fields))
        )
        self.meals.list_for_household.side_effect = lambda household_id, *, with_deducted=False: [
            box for box in home.boxes if with_deducted or box.id not in home.planner
        ]
        self.meals.lock_for_reserving.side_effect = lambda household_id, ids: {box.id for box in home.boxes} & set(ids)
        self.meals.planned_from_of.side_effect = lambda household_id, ids: {
            box.id: box.planned_from for box in home.boxes if box.id in ids and box.planned_from is not None
        }
        self.meals.planner_reserved.side_effect = lambda household_id, ids, *, except_day=None: {
            meal_id for meal_id, day in home.planner.items() if meal_id in ids and day != except_day
        }

    def ready(self, day: date, plan_id=PLAN_ID) -> httpx.Response:
        return self.client.get(f"/api/v1/plans/{plan_id}/days/{day.isoformat()}/ready-meals", headers=self.headers)

    def read(self, day: date) -> dict:
        resp = self.ready(day)
        assert resp.status_code == 200, resp.text
        return resp.json()

    def eat(self, day: date, meal_ids) -> httpx.Response:
        source = {"from": "freezer", "mealIds": [str(meal_id) for meal_id in meal_ids]}
        body = {"date": day.isoformat(), "kind": "needLeftovers", "note": None, "source": source}
        return self.client.post("/api/v1/events", json=body, headers=self.headers)


@pytest.fixture
def api(
    client,
    local_auth_header,
    mock_plan_repository,
    mock_event_repository,
    mock_freezer_meal_repository,
    mock_settings_repository,
) -> Api:
    return Api(
        client,
        local_auth_header,
        mock_plan_repository,
        mock_event_repository,
        mock_freezer_meal_repository,
        mock_settings_repository,
    )


@pytest.fixture
def home() -> Household:
    return Household()


# ───────── Every box and every day, on random plans ─────────

SEEDS = range(30)


def _random_household(random: Random) -> Household:
    home = Household(default_servings=random.randint(1, 8))
    for recipe in (STEW, SOUP, PIE):
        for _ in range(random.choice([0, 0, 1, 2, 3, 5])):
            planned = random.choice(DAYS) if random.random() < 0.3 else None
            added = TODAY - timedelta(days=random.randint(0, 40))
            meal_id = home.box(random.randint(1, 6), recipe, added=added, planned_from=planned)
            if random.random() < 0.3:
                home.planner[meal_id] = random.choice(DAYS)
    # A day whose leftovers the next day eats, with no other event on either.
    source = random.choice(DAYS[2:-1])
    eating = source + timedelta(days=1)
    home.event(eating, "needLeftovers", source_day=source)
    for day in DAYS:
        if day in (source, eating):
            continue
        for kind in random.sample(sorted(COMBINES), random.choice([0, 0, 0, 1, 1, 2])):
            free = [box.id for box in home.boxes if box.id not in home.planner]
            taken = {meal_id for event in home.events for meal_id in event.meal_ids}
            free = [meal_id for meal_id in free if meal_id not in taken]
            match kind:
                case "moreServings":
                    home.event(day, kind, servings=random.randint(1, 9))
                case "limitedTime":
                    home.event(day, kind, max_minutes=20)
                case "special":
                    home.event(day, kind, tag="Fest")
                case "needLeftovers" if free and random.random() < 0.3:
                    home.event(day, kind, meal_ids=(random.choice(free),))
                case "needLeftovers":
                    home.event(day, kind, source_day=day - timedelta(days=random.randint(1, 2)))
                case _:
                    home.event(day, kind)
    return home


@pytest.mark.parametrize("seed", SEEDS)
def test_what_is_listed_is_exactly_what_create_event_accepts(api, seed):
    home = _random_household(Random(seed))
    api.store(home)
    for day in DAYS:
        answer = api.read(day)
        accepted: Counter[str] = Counter()
        for box in home.boxes:
            resp = api.eat(day, [box.id])
            assert resp.status_code in (201, 409, 422), resp.text
            if resp.status_code == 201:
                accepted[str(box.recipe_id)] += box.servings
        assert {meal["recipeId"]: meal["availableServings"] for meal in answer["meals"]} == accepted, day

        servings = {str(box.id): box.servings for box in home.boxes}
        for meal in answer["meals"]:
            resp = api.eat(day, meal["mealIds"])
            assert resp.status_code == 201, resp.text
            assert resp.json()["source"]["mealIds"] == meal["mealIds"]
            assert meal["servings"] == sum(servings[meal_id] for meal_id in meal["mealIds"])
            assert meal["servings"] >= min(home.default_servings, meal["availableServings"])
        # A box that is there and made before the day is refused only by the day itself.
        if answer["refusal"] is not None:
            assert answer["meals"] == []
            for box in home.boxes:
                if box.planned_from is None or box.planned_from < day:
                    problem = api.eat(day, [box.id]).json()
                    assert (problem.get("code"), problem["detail"]) == (
                        answer["refusal"]["code"],
                        answer["refusal"]["detail"],
                    )


@pytest.mark.parametrize("seed", SEEDS)
def test_the_boxes_to_take_are_the_planners_when_the_freezer_has_enough(api, seed):
    home = _random_household(Random(seed))
    api.store(home)
    for day in DAYS:
        reserved = {meal_id for event in home.events for meal_id in event.meal_ids}
        reserved |= {meal_id for meal_id, other in home.planner.items() if other != day}
        for meal in api.read(day)["meals"]:
            stock = ReadyStock(
                ReadyMeal(box.id, box.recipe_id, "", box.servings, box.added_on)
                for box in home.boxes
                if box.id not in reserved and (box.planned_from is None or box.planned_from < TODAY)
            )
            planners = stock.take(home.default_servings, {uuid.UUID(meal["recipeId"])})
            if planners is not None:
                assert meal["mealIds"] == [str(box.id) for box in planners], day


def test_the_random_households_have_every_answer(api):
    seen: Counter[str] = Counter()
    for seed in SEEDS:
        home = _random_household(Random(seed))
        api.store(home)
        for day in DAYS:
            answer = api.read(day)
            refusal = answer["refusal"]
            seen["listed" if answer["meals"] else "nothing" if refusal is None else str(refusal["code"])] += 1
            planned = {str(box.id) for box in home.boxes if box.planned_from and box.planned_from >= TODAY}
            for meal in answer["meals"]:
                seen["some of them" if meal["servings"] < meal["availableServings"] else "all"] += 1
                seen["not enough"] += meal["servings"] < home.default_servings
                seen["a planned box"] += not planned.isdisjoint(meal["mealIds"])
    expected = {"listed", "nothing", "None", "eventKindTaken", "eventKindsClash", "leftoversSourceInUse"}
    assert seen.keys() == expected | {"some of them", "all", "not enough", "a planned box"}
    assert min(seen.values()) >= 3, seen


# ───────── The three cases the app got wrong ─────────


def test_an_empty_day_covers_the_default_servings(api, home):
    home.default_servings = 6
    oldest, second = home.box(4), home.box(4, added=date(2026, 11, 2))
    home.box(4, added=date(2026, 11, 3))
    api.store(home)

    assert api.read(TUESDAY) == {
        "meals": [
            {"recipeId": str(STEW), "mealIds": [str(oldest), str(second)], "servings": 8, "availableServings": 12}
        ],
        "refusal": None,
    }


def test_a_day_with_more_servings_cant_eat_boxes(api, home):
    box = home.box(4)
    home.event(TUESDAY, "moreServings", servings=8)
    api.store(home)

    answer = api.read(TUESDAY)

    assert answer["meals"] == []
    assert answer["refusal"]["code"] == "eventKindsClash"
    assert answer["refusal"]["event"] == {"date": TUESDAY.isoformat(), "kind": "moreServings"}
    resp = api.eat(TUESDAY, [box])
    assert (resp.status_code, resp.json()["code"]) == (409, "eventKindsClash")


def test_a_day_without_cooking_can_eat_boxes(api, home):
    box = home.box(4)
    home.event(TUESDAY, "noCooking")
    api.store(home)

    assert [meal["mealIds"] for meal in api.read(TUESDAY)["meals"]] == [[str(box)]]
    assert api.eat(TUESDAY, [box]).status_code == 201


# ───────── Which boxes, and the reasons ─────────


def test_a_reserved_box_and_one_frozen_on_the_day_or_later_are_never_listed(api, home):
    by_event, by_planner = home.box(4), home.box(4)
    same_day, later = home.box(4, planned_from=TUESDAY), home.box(4, planned_from=WEDNESDAY)
    home.event(THURSDAY, "needLeftovers", meal_ids=(by_event,))
    home.planner[by_planner] = WEDNESDAY
    api.store(home)

    assert api.read(TUESDAY) == {"meals": [], "refusal": None}
    assert [api.eat(TUESDAY, [box]).status_code for box in (by_event, by_planner, same_day, later)] == [
        409,
        409,
        422,
        422,
    ]


def test_a_box_the_planner_gave_the_day_itself_is_listed(api, home):
    box = home.box(4)
    home.planner[box] = TUESDAY
    api.store(home)

    assert [meal["mealIds"] for meal in api.read(TUESDAY)["meals"]] == [[str(box)]]


def test_a_planned_box_is_taken_only_when_the_freezer_isnt_enough(api, home):
    small = [home.box(2, added=date(2026, 11, day)) for day in (1, 2)]
    planned = home.box(6, planned_from=MONDAY)
    api.store(home)
    assert [meal["mealIds"] for meal in api.read(TUESDAY)["meals"]] == [[str(box) for box in small]]

    home.default_servings = 6
    api.store(home)
    assert [meal["mealIds"] for meal in api.read(TUESDAY)["meals"]] == [[str(planned)]]


def test_all_boxes_are_taken_when_they_arent_enough(api, home):
    boxes = [home.box(1), home.box(2, added=date(2026, 11, 2))]
    api.store(home)

    [meal] = api.read(TUESDAY)["meals"]

    assert (meal["mealIds"], meal["servings"], meal["availableServings"]) == ([str(box) for box in boxes], 3, 3)


def test_the_reason_names_the_day_that_eats_the_leftovers(api, home):
    home.box(4)
    home.event(WEDNESDAY, "needLeftovers", source_day=TUESDAY)
    api.store(home)

    refusal = api.read(TUESDAY)["refusal"]

    assert refusal["code"] == "leftoversSourceInUse"
    assert refusal["event"] == {"date": WEDNESDAY.isoformat(), "kind": "needLeftovers"}


def test_a_day_before_today_says_why_without_a_code(api, home):
    box = home.box(4)
    api.store(home)

    answer = api.read(YESTERDAY)

    assert answer == {
        "meals": [],
        "refusal": {"code": None, "detail": "date is before today (2026-12-14).", "event": None},
    }
    resp = api.eat(YESTERDAY, [box])
    assert (resp.status_code, resp.json()["detail"]) == (422, answer["refusal"]["detail"])


def test_a_day_outside_the_plan_or_an_unknown_plan_is_404(api, home):
    api.store(home)
    assert api.ready(DAYS[-1] + timedelta(days=1)).status_code == 404
    api.plans.get.return_value = None
    assert api.ready(TUESDAY, uuid.uuid4()).status_code == 404


def test_the_read_locks_and_changes_nothing(api, home):
    home.box(4)
    api.store(home)

    api.read(TUESDAY)

    locks: list[MagicMock] = [api.plans.lock_plans, api.meals.lock_for_reserving, api.meals.available]
    for call in [*locks, api.events.create, api.plans.save_days]:
        call.assert_not_awaited()
