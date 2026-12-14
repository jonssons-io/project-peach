"""
Shopping lists end to end (#76), against the database of the local compose stack.

The lists of the active plan are one per shopping day (the big shop, then each weekly shop), rebuilt from the plan when
a day settles: what perishable, freezable and other ingredients go where, what a dinner's freezer packs take off,
hand-added dinners, and a clear. What the household does to them (status, at home, move, finish, confirm inventory)
survives a rebuild, a rebuild that finds nothing to change writes nothing, and the rebuild, item writes and moves wait
for each other without a deadlock. Every response is checked against openapi/peach.yaml. Every test uses its own
household.
"""

# ruff: noqa: F811 (the imported fixtures are used by name)
from __future__ import annotations

import asyncio
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import asyncpg
import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.services.deps import plan_service_for
from app.weekdays import WEEKDAYS
from tests.integration.live_api_utils import base_url, request
from tests.integration.test_freezer_planning_flow import client, household, today  # noqa: F401 (fixtures)
from tests.integration.test_plans_flow import _active_plan, _put_settings, _query

LISTS = "/api/v1/shopping-lists"
DAYS = "/api/v1/plans/days"
CLEAR = "/api/v1/plans/current/clear"


class Kitchen:
    """A household's ingredients and recipes, made through the API. Lök is perishable, Fisk and Bacon freezable,
    Pasta and Salt neither. The big and weekly shopping day are today's weekday, so a plan from today has its big shop
    today and a weekly shop every seventh day."""

    def __init__(self, client: httpx.Client, headers: dict[str, str], today: date) -> None:
        self.client, self.headers, self.today = client, headers, today
        self.category = self._post("/api/v1/store-categories", {"name": "Mat"})["id"]
        self.ingredients = {
            "Lök": self._ingredient("Lök", fresh=True),
            "Fisk": self._ingredient("Fisk", mode="wholePack"),
            "Bacon": self._ingredient("Bacon", mode="loose"),
            "Pasta": self._ingredient("Pasta"),
            "Salt": self._ingredient("Salt"),
            "Broccoli": self._ingredient("Broccoli", fresh=True),
        }
        self.recipes: dict[str, str] = {}
        self.set_shopping_days(WEEKDAYS[today.weekday()], WEEKDAYS[today.weekday()])

    def set_shopping_days(self, big: str, weekly: str) -> None:
        _put_settings(
            self.client,
            self.headers,
            bigShoppingDay=big,
            weeklyShoppingDay=weekly,
            proteinGapDays=0,
            proteinFamilyGapDays=0,
            recipeGapDays=0,
        )

    def _post(self, path: str, body: dict) -> dict:
        resp = request(self.client, "POST", path, headers=self.headers, json=body)
        assert resp.status_code == 201, resp.text
        return resp.json()

    def _ingredient(self, name: str, *, fresh: bool = False, mode: str | None = None) -> str:
        return self._post(
            "/api/v1/ingredients",
            {
                "name": name,
                "storeCategoryId": self.category,
                "baseUnit": "g",
                "fresh": fresh,
                "canBeFrozen": mode is not None,
                "freezerMode": mode,
                "thawDaysAhead": None if mode is None else 1,
                "isProtein": False,
                "proteinFamilyId": None,
            },
        )["id"]

    def recipe(self, name: str, lines: dict[str, int], *, servings: int = 4, side: str | None = None, is_side=False):
        self.recipes[name] = self._post(
            "/api/v1/recipes",
            {
                "name": name,
                "servings": servings,
                "cookingMinutes": 30,
                "lines": [{"ingredientId": self.ingredients[i], "amount": a} for i, a in lines.items()],
                "instructions": None,
                "sourceUrl": None,
                "leftoverFriendly": False,
                "freezable": False,
                "specialTags": [],
                "mainProteinIngredientId": None,
                "emoji": None,
                "isSide": is_side,
                "sides": [] if side is None else [{"kind": "recipe", "recipeId": self.recipes[side]}],
            },
        )["id"]

    def side(self, plan_id: uuid.UUID, offset: int, ingredient: str) -> None:
        """Serve a plain ingredient as the side of a day's dinner (it has to be one of the recipe's sides)."""
        _query(
            "INSERT INTO recipe_sides (recipe_id, position, household_id, ingredient_id)"
            " SELECT r.id, COALESCE((SELECT max(position) + 1 FROM recipe_sides WHERE recipe_id = r.id), 0),"
            " r.household_id, $2 FROM recipes r JOIN plan_days d ON d.recipe_id = r.id"
            " WHERE d.plan_id = $1 AND d.day = $3"
            " ON CONFLICT (recipe_id, ingredient_id) DO NOTHING",
            plan_id,
            uuid.UUID(self.ingredients[ingredient]),
            self.today + timedelta(days=offset),
        )
        _query(
            "UPDATE plan_days SET side_ingredient_id = $3 WHERE plan_id = $1 AND day = $2",
            plan_id,
            self.today + timedelta(days=offset),
            uuid.UUID(self.ingredients[ingredient]),
        )

    def pack(self, ingredient: str, size: int) -> str:
        return self._post("/api/v1/freezer-packs", {"ingredientId": self.ingredients[ingredient], "size": size})["id"]

    def plan(self, org_id: str, days: dict[int, str | None]) -> uuid.UUID:
        """An active plan written to the database: dinners by offset from today."""
        return _active_plan(
            org_id, {self.today + timedelta(days=n): None if r is None else self.recipes[r] for n, r in days.items()}
        )


@pytest.fixture
def kitchen(client, household, today) -> Kitchen:
    _, headers = household
    kitchen = Kitchen(client, headers, today)
    kitchen.recipe("Gryta", {"Lök": 200, "Fisk": 600, "Pasta": 400, "Salt": 5})
    kitchen.recipe("Soppa", {"Lök": 100, "Bacon": 100, "Salt": 5}, servings=2)
    kitchen.recipe("Sallad", {"Lök": 50, "Salt": 1}, servings=2, is_side=True)
    kitchen.recipe("Gryta med sallad", {"Pasta": 100}, side="Sallad")
    return kitchen


def _settle(org_id: str) -> None:
    """The stash worker's pass for one household, which also rebuilds its shopping lists."""

    async def run() -> None:
        engine = create_async_engine(os.environ["LIVE_DATABASE_URL"].replace("postgresql://", "postgresql+asyncpg://"))
        try:
            async with async_sessionmaker(engine, expire_on_commit=False)() as session:
                await plan_service_for(session).settle(org_id)
                await session.commit()
        finally:
            await engine.dispose()

    asyncio.run(run())


def _lists(client, headers) -> list[dict]:
    resp = request(client, "GET", LISTS, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _items(shopping_list: dict) -> dict[str, dict]:
    return {item["name"]: item for item in shopping_list["items"]}


def _amounts(shopping_list: dict) -> dict[str, float]:
    return {name: item["amount"] for name, item in _items(shopping_list).items()}


def _item_path(shopping_list: dict, name: str, tail: str) -> str:
    return f"{LISTS}/{shopping_list['id']}/items/{_items(shopping_list)[name]['id']}/{tail}"


def _status(client, headers, shopping_list: dict, name: str, status: str) -> httpx.Response:
    return request(client, "PUT", _item_path(shopping_list, name, "status"), headers=headers, json={"status": status})


def _at_home(client, headers, shopping_list: dict, name: str, amount: float | None) -> httpx.Response:
    return request(client, "PUT", _item_path(shopping_list, name, "at-home"), headers=headers, json={"amount": amount})


def _xmin(org_id: str) -> list:
    """A fingerprint of every shopping row: any write to a row changes it."""
    return [
        tuple(row)
        for row in _query(
            "SELECT 'l', id::text, xmin::text FROM shopping_lists WHERE household_id = $1"
            " UNION ALL SELECT 'i', id::text, xmin::text FROM shopping_items WHERE household_id = $1 ORDER BY 1, 2",
            org_id,
        )
    ]


# ───────── Which lists there are ─────────


def test_the_lists_need_a_token(client):
    for method, path in [("GET", LISTS), ("POST", f"{LISTS}/confirm-inventory")]:
        assert client.request(method, path).status_code == 401


def test_without_an_active_plan_there_are_no_lists(client, household, kitchen, today):
    org_id, headers = household
    assert _lists(client, headers) == []
    draft = request(
        client,
        "POST",
        "/api/v1/plans",
        headers=headers,
        json={"firstDay": today.isoformat(), "lastDay": (today + timedelta(days=9)).isoformat()},
    )
    assert draft.status_code == 201, draft.text
    # A draft has no lists.
    assert _lists(client, headers) == []


def test_every_shopping_day_has_a_list_also_one_with_nothing_to_buy(client, household, kitchen, today):
    org_id, headers = household
    plan_id = kitchen.plan(org_id, {0: "Gryta", 1: None, 15: "Gryta"})
    _settle(org_id)

    lists = _lists(client, headers)

    assert [(item["kind"], item["shoppingDay"]) for item in lists] == [
        ("big", today.isoformat()),
        ("perishables", (today + timedelta(days=7)).isoformat()),
        ("perishables", (today + timedelta(days=14)).isoformat()),
    ]
    assert {item["planId"] for item in lists} == {str(plan_id)}
    # The big list buys for the plan's days, a weekly one from its shopping day to the day before the next.
    assert [(item["firstDay"], item["lastDay"]) for item in lists] == [
        (today.isoformat(), (today + timedelta(days=15)).isoformat()),
        ((today + timedelta(days=7)).isoformat(), (today + timedelta(days=13)).isoformat()),
        ((today + timedelta(days=14)).isoformat(), (today + timedelta(days=20)).isoformat()),
    ]
    # The second list has nothing to buy: it is there, empty and not finished.
    assert lists[1]["items"] == [] and lists[1]["finished"] is False

    # It keeps its id across rebuilds, also when a dinner on another list goes, and a row can be moved onto it.
    empty_id = lists[1]["id"]
    _settle(org_id)
    again = _lists(client, headers)
    assert [item["id"] for item in again] == [item["id"] for item in lists]
    big = again[0]
    moved = request(
        client,
        "POST",
        _item_path(big, "Lök", "move"),
        headers=headers,
        json={"toListId": empty_id},
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["id"] == empty_id and [item["name"] for item in moved.json()["items"]] == ["Lök"]
    # Once the row is on it the list isn't empty, and an empty one next to it is still there.
    _settle(org_id)
    last = _lists(client, headers)
    assert [item["id"] for item in last][:2] == [big["id"], empty_id]
    assert len(last) == 3


def test_perishables_go_on_each_weeks_list_and_freezable_and_dry_goods_on_the_big_list(
    client, household, kitchen, today
):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta", 8: "Gryta"})
    _settle(org_id)

    big, week_2 = _lists(client, headers)

    # Week 1 is all on the big list, and from week 2 only what keeps (freezable Fisk, Pasta and Salt, neither fresh).
    assert _amounts(big) == {"Lök": 200, "Fisk": 1200, "Pasta": 800, "Salt": 10}
    assert _amounts(week_2) == {"Lök": 200}
    item = _items(big)["Fisk"]
    assert item["unit"] == "g" and item["storeCategoryId"] == kitchen.category and item["status"] == "toBuy"
    assert item["atHomeAmount"] is None and item["ingredientId"] == kitchen.ingredients["Fisk"]


def test_amounts_follow_the_dinners_servings_and_a_side_recipe_adds_its_lines(client, household, kitchen, today):
    org_id, headers = household
    plan_id = kitchen.plan(org_id, {0: "Soppa", 1: "Gryta med sallad"})
    # Soppa is for 2: 4 servings double it. The second dinner is cooked for 6: the side recipe is for 2, so it triples.
    _query(
        "UPDATE plan_days SET servings = 6, side_recipe_id = $3 WHERE plan_id = $1 AND day = $2",
        plan_id,
        today + timedelta(days=1),
        uuid.UUID(kitchen.recipes["Sallad"]),
    )
    _settle(org_id)

    big = _lists(client, headers)[0]

    # Lök: Soppa 100 g x 2 + Sallad 50 g x 3. Pasta: 100 g x 6 / 4. Bacon: 100 g x 2. Salt: Soppa 5 x 2 + Sallad 1 x 3.
    assert _amounts(big) == {"Lök": 350, "Bacon": 200, "Pasta": 150, "Salt": 13}


def test_what_the_freezer_covers_is_taken_off_per_dinner_and_a_line_is_dropped_when_all_of_it_is_covered(
    client, household, kitchen, today
):
    org_id, headers = household
    kitchen.pack("Fisk", 600)
    kitchen.pack("Bacon", 150)
    kitchen.plan(org_id, {0: "Gryta", 1: "Soppa"})
    _settle(org_id)

    big = _lists(client, headers)[0]

    # Fisk's whole pack covers the 600 g and Bacon's pack 150 of the 200 g needed: the packs are the plan's `packs`.
    assert _amounts(big) == {"Lök": 400, "Pasta": 400, "Salt": 15, "Bacon": 50}


def test_a_pack_deleted_or_added_changes_the_lists_when_the_stash_pass_settles(client, household, kitchen, today):
    org_id, headers = household
    pack = kitchen.pack("Fisk", 600)
    kitchen.plan(org_id, {0: "Gryta"})
    _settle(org_id)
    assert "Fisk" not in _amounts(_lists(client, headers)[0])

    resp = request(client, "DELETE", f"/api/v1/freezer-packs/{pack}", headers=headers)
    assert resp.status_code == 204, resp.text
    _settle(org_id)

    assert _amounts(_lists(client, headers)[0])["Fisk"] == 600


def test_a_dinner_before_today_counts_for_nothing(client, household, kitchen, today):
    org_id, headers = household
    kitchen.plan(org_id, {-2: "Gryta", 0: "Soppa"})
    _settle(org_id)

    # The plan started two days ago, so its big shop was a week ago and today is its first weekly shop: Lök is on that
    # list. Yesterday's Gryta counts for nothing.
    big, weekly = _lists(client, headers)
    assert _amounts(big) == {"Bacon": 200, "Salt": 10}
    assert _amounts(weekly) == {"Lök": 200}


# ───────── Hand-added dinners and a clear ─────────


def _hand_add(client, headers, day: date, recipe_id: str) -> None:
    resp = request(client, "PUT", f"{DAYS}/{day}/dinner", headers=headers, json={"recipeId": recipe_id})
    assert resp.status_code == 200, resp.text


def test_a_hand_added_dinner_inside_the_plan_counts_like_a_plan_dinner(client, household, kitchen, today):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta", 3: None, 9: "Gryta"})
    _settle(org_id)

    # A day with no dinner inside the plan's span is planned by hand, and the request rebuilds the lists.
    _hand_add(client, headers, today + timedelta(days=3), kitchen.recipes["Gryta"])

    big, week_2 = _lists(client, headers)[:2]
    assert _amounts(big) == {"Lök": 400, "Fisk": 1800, "Pasta": 1200, "Salt": 15}
    assert _amounts(week_2) == {"Lök": 200}


def test_a_hand_added_dinner_outside_the_plan_lands_on_its_own_weeks_list_dry_goods_too(
    client, household, kitchen, today
):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Soppa", 2: "Soppa"})
    _settle(org_id)
    assert len(_lists(client, headers)) == 1

    # Ten days after the plan: the week of its own, a list that didn't exist is added.
    _hand_add(client, headers, today + timedelta(days=12), kitchen.recipes["Gryta"])

    lists = _lists(client, headers)
    assert [item["shoppingDay"] for item in lists] == [today.isoformat(), (today + timedelta(days=7)).isoformat()]
    assert _amounts(lists[0]) == {"Lök": 400, "Bacon": 400, "Salt": 20}
    assert _amounts(lists[1]) == {"Lök": 200, "Fisk": 600, "Pasta": 400, "Salt": 5}
    assert (lists[1]["planId"], lists[1]["kind"]) == (None, "perishables")
    assert lists[1]["lastDay"] == (today + timedelta(days=13)).isoformat()


def test_a_hand_added_dinner_before_the_plan_lands_on_the_big_list(client, household, kitchen, today):
    org_id, headers = household
    kitchen.plan(org_id, {3: "Soppa", 5: "Soppa"})
    _settle(org_id)
    # The plan's big shop is the last shopping weekday on or before its first day, today for these settings.
    _hand_add(client, headers, today + timedelta(days=1), kitchen.recipes["Gryta"])

    big = _lists(client, headers)[0]

    assert big["firstDay"] == (today + timedelta(days=1)).isoformat()
    assert _amounts(big) == {"Lök": 600, "Bacon": 400, "Salt": 25, "Fisk": 600, "Pasta": 400}


def test_clearing_the_plan_removes_its_lists_but_the_lists_of_hand_added_dinners_stay(
    client, household, kitchen, today
):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta", 1: "Soppa"})
    _settle(org_id)
    # A hand-added dinner in the week after the plan has a list that is not the plan's own.
    _hand_add(client, headers, today + timedelta(days=9), kitchen.recipes["Soppa"])
    big, hand = _lists(client, headers)
    assert (big["kind"], hand["planId"]) == ("big", None)
    assert _status(client, headers, hand, "Bacon", "inBasket").status_code == 200

    resp = request(client, "POST", CLEAR, headers=headers)
    assert resp.status_code == 200, resp.text

    # The plan is gone with its lists, and the hand-added dinner's list stays, with its id and its state.
    (kept,) = _lists(client, headers)
    assert kept["id"] == hand["id"] and kept["planId"] is None
    assert _items(kept)["Bacon"]["status"] == "inBasket"
    kitchen.plan(org_id, {2: "Soppa"})
    _settle(org_id)
    fresh = _lists(client, headers)[0]
    assert fresh["id"] not in (big["id"], hand["id"]) and fresh["kind"] == "big"


def test_hand_added_dinners_make_lists_with_no_plan_and_no_filler_weeks(client, household, kitchen, today):
    org_id, headers = household
    assert _lists(client, headers) == []

    _hand_add(client, headers, today + timedelta(days=1), kitchen.recipes["Gryta"])
    _hand_add(client, headers, today + timedelta(days=22), kitchen.recipes["Soppa"])

    first, third = _lists(client, headers)
    # One list per week that has a dinner: the weeks between have none, and no list is the big one.
    assert (first["planId"], first["kind"], first["shoppingDay"]) == (None, "perishables", today.isoformat())
    assert third["shoppingDay"] == (today + timedelta(days=21)).isoformat() and third["planId"] is None
    # Dry and freezable goods are on them too, since no big shop covers them.
    assert _amounts(first) == {"Lök": 200, "Fisk": 600, "Pasta": 400, "Salt": 5}
    assert _amounts(third) == {"Lök": 200, "Bacon": 200, "Salt": 10}
    # A list's rows work as any: tick one, and a rebuild keeps it.
    assert _status(client, headers, first, "Pasta", "inBasket").status_code == 200
    _settle(org_id)
    assert _items(_lists(client, headers)[0])["Pasta"]["status"] == "inBasket"


# ───────── A plain ingredient side ─────────


def test_a_plain_ingredient_side_is_one_item_with_no_amount_per_ingredient_and_list(client, household, kitchen, today):
    org_id, headers = household
    plan_id = kitchen.plan(org_id, {0: "Gryta", 1: "Gryta", 9: "Gryta"})
    for offset in (0, 1, 9):
        kitchen.side(plan_id, offset, "Broccoli")
    _settle(org_id)

    big, week_2 = _lists(client, headers)

    broccoli = _items(big)["Broccoli"]
    assert (broccoli["amount"], broccoli["unit"], broccoli["atHomeAmount"], broccoli["status"]) == (
        None,
        None,
        None,
        "toBuy",
    )
    # One item for the two dinners of week 1, one on week 2's list (Broccoli is perishable), and none summed.
    assert _items(week_2)["Broccoli"]["amount"] is None
    assert [item["name"] for item in big["items"]].count("Broccoli") == 1
    assert _amounts(big)["Pasta"] == 1200  # the pasta is not perishable, so all three dinners shop it on the big list


def test_a_plain_side_has_no_amount_at_home_is_ticked_and_bought_like_any_item(client, household, kitchen, today):
    org_id, headers = household
    plan_id = kitchen.plan(org_id, {0: "Gryta"})
    kitchen.side(plan_id, 0, "Broccoli")
    _settle(org_id)
    big = _lists(client, headers)[0]

    refused = _at_home(client, headers, big, "Broccoli", 100)
    assert refused.status_code == 422 and refused.json()["code"] == "atHomeNotApplicable"
    assert _at_home(client, headers, big, "Broccoli", None).status_code == 200
    assert _status(client, headers, big, "Broccoli", "inBasket").json()["status"] == "inBasket"
    done = request(client, "POST", f"{LISTS}/{big['id']}/finish", headers=headers).json()
    _settle(org_id)

    # Bought for good: gone from the list, and a rebuild doesn't bring it back.
    assert "Broccoli" not in _items(done) and "Broccoli" not in _items(_lists(client, headers)[0])


def test_a_plain_side_next_to_the_same_ingredient_with_an_amount_is_a_row_of_its_own(client, household, kitchen, today):
    org_id, headers = household
    kitchen.recipe("Broccolisoppa", {"Broccoli": 300})
    plan_id = kitchen.plan(org_id, {0: "Broccolisoppa", 1: "Gryta"})
    kitchen.side(plan_id, 1, "Broccoli")
    _settle(org_id)

    big = _lists(client, headers)[0]

    rows = [item for item in big["items"] if item["name"] == "Broccoli"]
    assert sorted(item["amount"] is None for item in rows) == [False, True]
    assert {item["amount"] for item in rows} == {300, None}


def test_a_plain_side_is_moved_into_the_same_ingredients_plain_row_and_keeps_the_amount_apart(
    client, household, kitchen, today
):
    org_id, headers = household
    plan_id = kitchen.plan(org_id, {0: "Gryta", 9: "Gryta"})
    kitchen.side(plan_id, 0, "Broccoli")
    kitchen.side(plan_id, 9, "Broccoli")
    _settle(org_id)
    big, week_2 = _lists(client, headers)

    moved = request(
        client, "POST", _item_path(big, "Broccoli", "move"), headers=headers, json={"toListId": week_2["id"]}
    )

    assert moved.status_code == 200
    # Merged into the plain row there, which keeps its id; it stays one row with no amount.
    assert [item["id"] for item in moved.json()["items"] if item["name"] == "Broccoli"] == [
        _items(week_2)["Broccoli"]["id"]
    ]
    assert "Broccoli" not in _items(_lists(client, headers)[0])
    _settle(org_id)
    assert "Broccoli" not in _items(_lists(client, headers)[0])


# ───────── What the household does survives a rebuild ─────────


def test_a_status_and_an_amount_at_home_are_set_not_toggled_and_survive_a_rebuild(client, household, kitchen, today):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta"})
    _settle(org_id)
    big = _lists(client, headers)[0]

    first = _status(client, headers, big, "Lök", "inBasket")
    second = _status(client, headers, big, "Lök", "inBasket")
    home = _at_home(client, headers, big, "Pasta", 150)

    assert first.status_code == second.status_code == 200 and first.json() == second.json()
    assert first.json()["status"] == "inBasket"
    assert home.json()["atHomeAmount"] == 150 and home.json()["status"] == "toBuy"
    # The recipe changes, so the plan needs more Pasta, and a rebuild keeps the ticks, the amount at home and the ids.
    recipe = request(client, "GET", f"/api/v1/recipes/{kitchen.recipes['Gryta']}", headers=headers).json()
    for line in recipe["lines"]:
        if line["ingredientId"] == kitchen.ingredients["Pasta"]:
            line["amount"] = 800
    recipe.pop("id")
    assert (
        request(client, "PUT", f"/api/v1/recipes/{kitchen.recipes['Gryta']}", headers=headers, json=recipe).status_code
        == 200
    )
    _settle(org_id)

    after = _lists(client, headers)[0]
    assert after["id"] == big["id"]
    assert _items(after)["Lök"]["status"] == "inBasket" and _items(after)["Lök"]["id"] == _items(big)["Lök"]["id"]
    assert _items(after)["Pasta"]["amount"] == 800 and _items(after)["Pasta"]["atHomeAmount"] == 150


def test_an_at_home_amount_is_checked_and_a_missing_list_or_item_is_404(client, household, kitchen, today):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta"})
    _settle(org_id)
    big = _lists(client, headers)[0]
    nothing = "00000000-0000-0000-0000-000000000000"

    too_large = _at_home(client, headers, big, "Pasta", 401)
    assert too_large.status_code == 422 and too_large.json()["code"] == "atHomeTooLarge"
    assert _at_home(client, headers, big, "Pasta", -1).status_code == 422
    assert _at_home(client, headers, big, "Pasta", 400).json()["atHomeAmount"] == 400
    assert _at_home(client, headers, big, "Pasta", None).json()["atHomeAmount"] is None
    assert _at_home(client, headers, big, "Pasta", 0).json()["atHomeAmount"] is None
    bad_status = request(client, "PUT", _item_path(big, "Pasta", "status"), headers=headers, json={"status": "bought"})
    assert bad_status.status_code == 422
    for path in (
        f"{LISTS}/{nothing}/items/{_items(big)['Pasta']['id']}/status",
        f"{LISTS}/{big['id']}/items/{nothing}/status",
    ):
        assert request(client, "PUT", path, headers=headers, json={"status": "toBuy"}).status_code == 404
    assert request(client, "POST", f"{LISTS}/{nothing}/finish", headers=headers).status_code == 404


def test_finish_removes_the_basket_for_good_and_a_rebuild_does_not_bring_it_back(client, household, kitchen, today):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta", 8: "Gryta"})
    _settle(org_id)
    big, week_2 = _lists(client, headers)[:2]
    for name, status in [("Lök", "inBasket"), ("Fisk", "nextTime"), ("Pasta", "haveAtHome")]:
        assert _status(client, headers, big, name, status).status_code == 200

    resp = request(client, "POST", f"{LISTS}/{big['id']}/finish", headers=headers)
    again = request(client, "POST", f"{LISTS}/{big['id']}/finish", headers=headers)

    assert resp.status_code == again.status_code == 200 and resp.json() == again.json()
    done = resp.json()
    # Lök is bought, Fisk is to buy again, Pasta waits for the inventory, Salt was never touched.
    assert _items(done)["Fisk"]["status"] == "toBuy" and _items(done)["Pasta"]["status"] == "haveAtHome"
    assert set(_items(done)) == {"Fisk", "Pasta", "Salt"} and done["finished"] is False
    _settle(org_id)
    assert set(_items(_lists(client, headers)[0])) == {"Fisk", "Pasta", "Salt"}
    # The week's own list is untouched.
    assert _lists(client, headers)[1] == week_2


def test_a_list_emptied_by_finishing_is_finished_and_a_dinner_that_comes_back_reopens_it(
    client, household, kitchen, today
):
    org_id, headers = household
    plan_id = kitchen.plan(org_id, {0: "Soppa"})
    _settle(org_id)
    big = _lists(client, headers)[0]
    for name in _items(big):
        assert _status(client, headers, big, name, "inBasket").status_code == 200

    done = request(client, "POST", f"{LISTS}/{big['id']}/finish", headers=headers).json()

    assert done["items"] == [] and done["finished"] is True
    _settle(org_id)
    assert _lists(client, headers)[0]["finished"] is True
    # A dinner that needs more reopens the list with just the difference to what was bought.
    _query("UPDATE plan_days SET servings = 6 WHERE plan_id = $1 AND day = $2", plan_id, today)
    _settle(org_id)
    reopened = _lists(client, headers)[0]
    assert reopened["finished"] is False and _amounts(reopened) == {"Lök": 100, "Bacon": 100, "Salt": 5}


def test_confirm_inventory_takes_what_is_at_home_off_every_list_for_good(client, household, kitchen, today):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta", 8: "Gryta", 15: "Soppa"})
    _settle(org_id)
    big, week_2 = _lists(client, headers)[:2]
    assert _status(client, headers, big, "Fisk", "haveAtHome").status_code == 200
    assert _at_home(client, headers, big, "Pasta", 300).status_code == 200
    assert _at_home(client, headers, week_2, "Lök", 200).status_code == 200
    assert _status(client, headers, week_2, "Lök", "haveAtHome").status_code == 200

    resp = request(client, "POST", f"{LISTS}/confirm-inventory", headers=headers)
    again = request(client, "POST", f"{LISTS}/confirm-inventory", headers=headers)

    assert resp.status_code == again.status_code == 200 and resp.json() == again.json()
    big, week_2, third = resp.json()
    assert _amounts(big) == {"Lök": 200, "Pasta": 500, "Salt": 20, "Bacon": 200}
    assert _items(big)["Pasta"]["atHomeAmount"] is None
    assert week_2["items"] == [] and week_2["finished"] is True and third["finished"] is False
    _settle(org_id)
    assert _lists(client, headers) == resp.json()


def test_a_move_adds_the_item_to_the_same_ingredient_or_makes_a_row_and_stays_away_after_a_rebuild(
    client, household, kitchen, today
):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta", 8: "Gryta", 15: "Soppa"})
    _settle(org_id)
    big, week_2, week_3 = _lists(client, headers)
    assert _at_home(client, headers, big, "Lök", 50).status_code == 200
    assert _status(client, headers, week_2, "Lök", "inBasket").status_code == 200

    merged = request(client, "POST", _item_path(big, "Lök", "move"), headers=headers, json={"toListId": week_2["id"]})
    row = request(client, "POST", _item_path(big, "Fisk", "move"), headers=headers, json={"toListId": week_3["id"]})

    assert merged.status_code == row.status_code == 200
    # Same ingredient: the amounts are added (and the at-home amounts), and the status is to buy.
    assert _items(merged.json())["Lök"]["amount"] == 400 and _items(merged.json())["Lök"]["atHomeAmount"] == 50
    assert _items(merged.json())["Lök"]["status"] == "toBuy"
    # No such ingredient there: its own row.
    assert row.json()["id"] == week_3["id"] and _amounts(row.json()) == {"Lök": 200, "Fisk": 1200}
    # The row that wasn't merged keeps its id on the new list, and the merged one is the target's row, with its id.
    assert _items(row.json())["Fisk"]["id"] == _items(big)["Fisk"]["id"]
    assert _items(merged.json())["Lök"]["id"] == _items(week_2)["Lök"]["id"]
    # A change queued for the moved row, sent to the list it is on now, still finds it.
    queued = request(
        client,
        "PUT",
        f"{LISTS}/{week_3['id']}/items/{_items(big)['Fisk']['id']}/status",
        headers=headers,
        json={"status": "inBasket"},
    )
    assert queued.status_code == 200 and queued.json()["status"] == "inBasket"
    after = _lists(client, headers)
    assert set(_amounts(after[0])) == {"Pasta", "Salt", "Bacon"} and _amounts(after[1])["Lök"] == 400
    _settle(org_id)
    assert _lists(client, headers) == after


def test_a_move_to_its_own_list_is_422_with_a_code_and_an_unknown_list_is_404_both_ways(
    client, household, kitchen, today
):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta"})
    _settle(org_id)
    big = _lists(client, headers)[0]
    nothing = "00000000-0000-0000-0000-000000000000"

    same = request(client, "POST", _item_path(big, "Lök", "move"), headers=headers, json={"toListId": big["id"]})
    assert same.status_code == 422 and same.json()["code"] == "moveToSameList"
    missing_target = request(
        client, "POST", _item_path(big, "Lök", "move"), headers=headers, json={"toListId": nothing}
    )
    assert missing_target.status_code == 404
    missing_source = request(
        client, "POST", f"{LISTS}/{nothing}/items/{nothing}/move", headers=headers, json={"toListId": big["id"]}
    )
    assert missing_source.status_code == 404
    # The own-list rule on a list that isn't there is still a 404.
    gone = request(
        client, "POST", f"{LISTS}/{nothing}/items/{nothing}/move", headers=headers, json={"toListId": nothing}
    )
    assert gone.status_code == 404


def test_an_at_home_amount_cut_down_by_a_rebuild_keeps_the_status(client, household, kitchen, today):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta"})
    _settle(org_id)
    big = _lists(client, headers)[0]
    assert _at_home(client, headers, big, "Pasta", 300).status_code == 200
    assert _status(client, headers, big, "Pasta", "haveAtHome").status_code == 200
    recipe = request(client, "GET", f"/api/v1/recipes/{kitchen.recipes['Gryta']}", headers=headers).json()
    for line in recipe["lines"]:
        if line["ingredientId"] == kitchen.ingredients["Pasta"]:
            line["amount"] = 200
    recipe.pop("id")
    put = request(client, "PUT", f"/api/v1/recipes/{kitchen.recipes['Gryta']}", headers=headers, json=recipe)
    assert put.status_code == 200
    _settle(org_id)

    pasta = _items(_lists(client, headers)[0])["Pasta"]

    # 300 g at home of 200 g now: cut to 200, and it is still found at home.
    assert (pasta["amount"], pasta["atHomeAmount"], pasta["status"]) == (200, 200, "haveAtHome")


def test_a_draft_merged_into_the_active_plan_keeps_the_lists_their_items_and_statuses(
    client, household, kitchen, today
):
    org_id, headers = household
    plan_id = kitchen.plan(org_id, {0: "Gryta", 1: "Gryta"})
    _settle(org_id)
    before = _lists(client, headers)
    assert _status(client, headers, before[0], "Pasta", "inBasket").status_code == 200
    assert _at_home(client, headers, before[0], "Fisk", 100).status_code == 200
    first = (today + timedelta(days=2)).isoformat()
    draft = request(
        client,
        "POST",
        "/api/v1/plans",
        headers=headers,
        json={"firstDay": first, "lastDay": (today + timedelta(days=9)).isoformat()},
    )
    assert draft.status_code == 201, draft.text

    confirmed = request(client, "POST", f"/api/v1/plans/{draft.json()['id']}/confirm", headers=headers)

    # The draft merged into the active plan, which keeps its id, so the list and its items keep theirs too.
    assert confirmed.status_code == 200 and confirmed.json()["id"] == str(plan_id)
    after = _lists(client, headers)
    assert after[0]["id"] == before[0]["id"] and after[0]["planId"] == str(plan_id)
    for name in ("Pasta", "Fisk"):
        assert _items(after[0])[name]["id"] == _items(before[0])[name]["id"]
    assert _items(after[0])["Pasta"]["status"] == "inBasket" and _items(after[0])["Fisk"]["atHomeAmount"] == 100
    # The plan now runs to the draft's last day, so the weekly list is new, and a queued tick on the old items works.
    assert len(after) == 2
    assert _status(client, headers, after[0], "Pasta", "toBuy").status_code == 200


# ───────── Polling ─────────


def test_the_lists_answer_an_etag_and_304_while_nothing_changed(client, household, kitchen, today):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta"})
    _settle(org_id)

    first = request(client, "GET", LISTS, headers=headers)
    etag = first.headers["ETag"]
    same = request(client, "GET", LISTS, headers=headers | {"If-None-Match": etag})
    weak = request(client, "GET", LISTS, headers=headers | {"If-None-Match": f'"other", W/{etag}'})
    star = request(client, "GET", LISTS, headers=headers | {"If-None-Match": "*"})

    assert first.status_code == 200 and etag.startswith('"')
    assert (same.status_code, weak.status_code, star.status_code) == (304, 304, 304)
    assert same.content == b"" and same.headers["ETag"] == etag
    # The same answer again has the same tag; any change has another.
    assert request(client, "GET", LISTS, headers=headers).headers["ETag"] == etag
    big = first.json()[0]
    assert _status(client, headers, big, "Pasta", "inBasket").status_code == 200
    changed = request(client, "GET", LISTS, headers=headers | {"If-None-Match": etag})
    assert changed.status_code == 200 and changed.headers["ETag"] != etag
    assert request(client, "GET", LISTS, headers=headers | {"If-None-Match": "nonsense"}).status_code == 200


# ───────── The shopping days change ─────────


def test_a_changed_big_shopping_day_keeps_the_big_list_and_a_changed_weekly_day_dates_the_weekly_lists_anew(
    client, household, kitchen, today
):
    org_id, headers = household
    kitchen.plan(org_id, {-3: "Soppa", 9: "Soppa"})
    _settle(org_id)
    before = _lists(client, headers)
    assert _status(client, headers, before[0], "Bacon", "inBasket").status_code == 200

    # The big shop moves a day earlier, the plan's first day being three days ago.
    other = WEEKDAYS[(today.weekday() - 1) % 7]
    kitchen.set_shopping_days(other, WEEKDAYS[today.weekday()])
    _settle(org_id)
    moved = _lists(client, headers)
    assert moved[0]["id"] == before[0]["id"] and moved[0]["shoppingDay"] != before[0]["shoppingDay"]
    assert _items(moved[0])["Bacon"]["status"] == "inBasket"
    # The earlier big shop day makes room for one more weekly list in front; the two that were there stay.
    assert [item["id"] for item in moved[-2:]] == [item["id"] for item in before[1:]]

    kitchen.set_shopping_days(other, WEEKDAYS[(today.weekday() + 2) % 7])
    _settle(org_id)
    weekly = _lists(client, headers)
    assert weekly[0]["id"] == before[0]["id"]
    assert not {item["id"] for item in weekly[1:]} & {item["id"] for item in before[1:]}
    stale = request(client, "POST", f"{LISTS}/{before[1]['id']}/finish", headers=headers)
    assert stale.status_code == 404


# ───────── A rebuild that finds nothing to change writes nothing ─────────


def test_a_rebuild_that_finds_nothing_to_change_writes_nothing(client, household, kitchen, today):
    org_id, headers = household
    kitchen.pack("Fisk", 600)
    kitchen.plan(org_id, {0: "Gryta", 8: "Soppa"})
    _settle(org_id)
    big = _lists(client, headers)[0]
    assert _status(client, headers, big, "Lök", "inBasket").status_code == 200
    assert _at_home(client, headers, big, "Pasta", 100).status_code == 200
    before = _xmin(org_id)
    assert before

    for _ in range(3):
        _settle(org_id)

    assert _xmin(org_id) == before


# ───────── Rebuild, item writes and moves wait for each other ─────────


def test_item_writes_moves_and_rebuilds_at_once_end_in_a_consistent_state_without_a_deadlock(
    client, household, kitchen, today
):
    org_id, headers = household
    kitchen.pack("Fisk", 600)
    kitchen.plan(org_id, {0: "Gryta", 8: "Gryta", 15: "Soppa"})
    _settle(org_id)
    big, week_2, week_3 = _lists(client, headers)

    def write(n: int) -> int:
        with httpx.Client(base_url=base_url(), timeout=60.0) as other:
            match n % 6:
                case 0:
                    return _status(other, headers, big, "Pasta", "inBasket" if n % 12 else "toBuy").status_code
                case 1:
                    return _at_home(other, headers, big, "Pasta", 50 + n).status_code
                case 2:
                    return request(
                        other, "POST", _item_path(week_2, "Lök", "move"), headers=headers, json={"toListId": big["id"]}
                    ).status_code
                case 3:
                    return request(
                        other, "POST", _item_path(big, "Lök", "move"), headers=headers, json={"toListId": week_2["id"]}
                    ).status_code
                case 4:
                    _settle(org_id)
                    return 200
                case _:
                    return request(other, "POST", f"{LISTS}/confirm-inventory", headers=headers).status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        codes = list(pool.map(write, range(48)))

    # Moves race each other, so a 404 (the item moved away first) is fine; a 500 or a hang is not.
    assert set(codes) <= {200, 404, 422}, codes
    final = _lists(client, headers)
    assert [item["id"] for item in final] == [big["id"], week_2["id"], week_3["id"]]
    # Whatever order they ran in, Lök is on the lists exactly once per dinner: 600 g, none lost, none doubled.
    assert sum(_amounts(item).get("Lök", 0) for item in final) == 600
    _settle(org_id)
    assert _lists(client, headers) == final


def test_a_write_waits_for_the_list_lock_a_rebuild_holds_and_a_rebuild_waits_for_a_writer(
    client, household, kitchen, today
):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta"})
    _settle(org_id)
    big = _lists(client, headers)[0]

    async def hold_while(action) -> float:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.fetch("SELECT id FROM shopping_lists WHERE id = $1 FOR UPDATE", uuid.UUID(big["id"]))
            loop = asyncio.get_running_loop()
            started = loop.time()
            future = loop.run_in_executor(None, action)
            await asyncio.sleep(1.0)
            assert not future.done(), "the write didn't wait for the list's lock"
            await transaction.commit()
            await asyncio.wait_for(future, 30)
            return loop.time() - started
        finally:
            await connection.close()

    def write() -> None:
        with httpx.Client(base_url=base_url(), timeout=60.0) as other:
            assert _status(other, headers, big, "Lök", "inBasket").status_code == 200

    assert asyncio.run(hold_while(write)) >= 1.0
    # A rebuild also waits, and a write then still lands after it.
    assert asyncio.run(hold_while(lambda: _settle(org_id))) >= 1.0
    assert _items(_lists(client, headers)[0])["Lök"]["status"] == "inBasket"


def test_a_move_locks_its_two_lists_in_id_order_whichever_way_it_goes(client, household, kitchen, today):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta", 8: "Gryta"})
    _settle(org_id)
    lists = _lists(client, headers)
    low, high = sorted(lists, key=lambda shopping_list: shopping_list["id"])

    async def blocked_on_high(source: dict, target: dict) -> None:
        """Hold `high`, start the move, and see that it holds `low` while it waits (so it took them in id order)."""
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        other = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.fetch("SELECT id FROM shopping_lists WHERE id = $1 FOR UPDATE", uuid.UUID(high["id"]))

            def move() -> int:
                with httpx.Client(base_url=base_url(), timeout=60.0) as http:
                    path = _item_path(source, "Lök", "move")
                    return request(http, "POST", path, headers=headers, json={"toListId": target["id"]}).status_code

            future = asyncio.get_running_loop().run_in_executor(None, move)
            await asyncio.sleep(1.0)
            assert not future.done(), "the move didn't wait for the list's lock"
            with pytest.raises(asyncpg.exceptions.LockNotAvailableError):
                await other.fetch("SELECT id FROM shopping_lists WHERE id = $1 FOR UPDATE NOWAIT", uuid.UUID(low["id"]))
            await transaction.commit()
            assert await asyncio.wait_for(future, 30) == 200
        finally:
            await other.close()
            await connection.close()

    # From the lower id to the higher, and then back (the item is now on the higher list as the lower list's amount).
    asyncio.run(blocked_on_high(low, high))
    asyncio.run(blocked_on_high(high, low))
