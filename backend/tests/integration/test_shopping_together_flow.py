"""
Shopping together end to end (#167), against the database of the local compose stack: who is still shopping a list
(`stillShopping`), finish with a body for one member and for everyone, the settle that only the last shopper or
`forEveryone` does (the one write of `bought`), replays, two finishes at once, and the ETag that follows. Every response
is checked against openapi/peach.yaml. Every test uses its own household.
"""

# ruff: noqa: F811 (the imported fixtures are used by name)
from __future__ import annotations

import os
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx

from tests.conftest import mint_local_token
from tests.integration.live_api_utils import request
from tests.integration.test_changes_after_shopping_flow import _bought
from tests.integration.test_freezer_planning_flow import client, household, today  # noqa: F401 (fixtures)
from tests.integration.test_shopping_lists_flow import (
    LISTS,
    _items,
    _lists,
    _settle,
    _status,
    _xmin,
    kitchen,  # noqa: F401 (fixtures)
)


def _member(name: str, org_id: str) -> dict[str, str]:
    """A member of the household; the fake Clerk gives `user_member_<name>` the first name <Name>."""
    token = mint_local_token(os.environ["LOCAL_JWT_SECRET"], f"user_member_{name}", org_id)
    return {"Authorization": f"Bearer {token}"}


def _finish(client, headers, shopping_list: dict, body: dict | None = None) -> httpx.Response:
    resp = request(client, "POST", f"{LISTS}/{shopping_list['id']}/finish", headers=headers, json=body)
    assert resp.status_code == 200, resp.text
    return resp


def _list(client, headers) -> dict:
    return _lists(client, headers)[0]


def _still(shopping_list: dict) -> list[str]:
    return [shopper["name"] for shopper in shopping_list["stillShopping"]]


def _shoppers(org_id: str) -> list[tuple[str, bool]]:
    from tests.integration.test_plans_flow import _query

    return [
        (row["member_id"], row["done"])
        for row in _query(
            "SELECT member_id, done FROM shopping_shoppers WHERE household_id = $1 ORDER BY started_at", org_id
        )
    ]


def _two_shoppers(client, household, kitchen):
    """Anna has Lök in the basket and Bo has Pasta, on the big list."""
    org_id, _ = household
    kitchen.plan(org_id, {0: "Gryta"})
    _settle(org_id)
    anna, bo = _member("anna", org_id), _member("bo", org_id)
    big = _list(client, anna)
    assert _status(client, anna, big, "Lök", "inBasket").status_code == 200
    assert _status(client, bo, big, "Pasta", "inBasket").status_code == 200
    return org_id, anna, bo, big


def test_a_member_who_sets_a_status_is_still_shopping_for_everyone_in_the_household(client, household, kitchen):
    org_id, anna, bo, big = _two_shoppers(client, household, kitchen)

    for headers in (anna, bo):
        listed = _list(client, headers)
        assert listed["stillShopping"] == [
            {"memberId": "user_member_anna", "name": "Anna"},
            {"memberId": "user_member_bo", "name": "Bo"},
        ]
    # Another list of the household has no shoppers.
    assert all(other["stillShopping"] == [] for other in _lists(client, anna) if other["id"] != big["id"])


def test_one_of_two_shoppers_finishing_keeps_the_shared_basket_and_the_last_one_buys_it_all(client, household, kitchen):
    org_id, anna, bo, big = _two_shoppers(client, household, kitchen)

    first = _finish(client, anna, big, {"inBasket": [_items(big)["Salt"]["id"]], "forEveryone": False}).json()

    assert _still(first) == ["Bo"] and first["finished"] is False
    assert {"Lök", "Pasta", "Salt"} <= set(_items(first))  # nothing came off the list
    assert _items(first)["Salt"]["status"] == "inBasket"
    assert _bought(org_id) == {}
    assert _shoppers(org_id) == [("user_member_anna", True), ("user_member_bo", False)]

    last = _finish(client, bo, big, {"inBasket": [], "forEveryone": False}).json()

    assert _still(last) == [] and "Lök" not in _items(last) and "Pasta" not in _items(last)
    assert _bought(org_id) == {("Lök", False): 200.0, ("Pasta", False): 400.0, ("Salt", False): 5.0}
    assert _shoppers(org_id) == []


def test_for_everyone_buys_the_basket_while_another_member_is_still_shopping(client, household, kitchen):
    org_id, anna, bo, big = _two_shoppers(client, household, kitchen)

    result = _finish(client, anna, big, {"inBasket": [], "forEveryone": True}).json()

    assert _still(result) == [] and "Lök" not in _items(result) and "Pasta" not in _items(result)
    assert _shoppers(org_id) == []
    assert _still(_list(client, bo)) == []


def test_finish_without_a_body_settles_as_it_did_before(client, household, kitchen):
    org_id, anna, bo, big = _two_shoppers(client, household, kitchen)

    result = _finish(client, anna, big).json()

    assert _still(result) == [] and "Lök" not in _items(result)
    assert _bought(org_id)[("Lök", False)] == 200.0


def test_a_replayed_finish_adds_nothing_and_writes_nothing(client, household, kitchen):
    org_id, anna, bo, big = _two_shoppers(client, household, kitchen)
    _finish(client, anna, big, {"inBasket": [], "forEveryone": True})
    bought, rows = _bought(org_id), _xmin(org_id)

    for body in (
        None,
        {"inBasket": [_items(big)["Lök"]["id"]], "forEveryone": False},
        {"inBasket": [str(uuid.uuid4())]},
    ):
        _finish(client, bo, big, body)

    assert _bought(org_id) == bought and _xmin(org_id) == rows


def test_a_tick_after_being_done_is_still_shopping_again_and_a_late_tick_on_a_bought_item_is_404(
    client, household, kitchen
):
    org_id, anna, bo, big = _two_shoppers(client, household, kitchen)
    _finish(client, anna, big, {"inBasket": [], "forEveryone": False})
    assert _still(_list(client, bo)) == ["Bo"]

    assert _status(client, anna, big, "Lök", "nextTime").status_code == 200
    assert _still(_list(client, bo)) == ["Anna", "Bo"]  # she keeps her place

    _finish(client, bo, big, {"inBasket": [], "forEveryone": True})
    late = _status(client, anna, big, "Pasta", "inBasket")
    assert late.status_code == 404


def test_unknown_ids_are_ignored_a_bad_body_is_422_and_an_unknown_list_is_404(client, household, kitchen):
    org_id, anna, bo, big = _two_shoppers(client, household, kitchen)

    ok = _finish(client, anna, big, {"inBasket": [str(uuid.uuid4())], "forEveryone": False}).json()
    assert _still(ok) == ["Bo"]
    bad = request(client, "POST", f"{LISTS}/{big['id']}/finish", headers=anna, json={"inBasket": ["not-an-id"]})
    assert bad.status_code == 422
    unknown = request(client, "POST", f"{LISTS}/{uuid.uuid4()}/finish", headers=anna, json={"inBasket": []})
    assert unknown.status_code == 404


def test_two_finishes_at_once_buy_the_basket_once(client, household, kitchen):
    org_id, anna, bo, big = _two_shoppers(client, household, kitchen)

    def finish(headers):
        with httpx.Client(base_url=str(client.base_url), timeout=30.0) as other:
            return request(other, "POST", f"{LISTS}/{big['id']}/finish", headers=headers, json={"inBasket": []})

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(finish, (anna, bo)))

    assert [r.status_code for r in results] == [200, 200]
    assert _bought(org_id) == {("Lök", False): 200.0, ("Pasta", False): 400.0}
    assert _shoppers(org_id) == []


def test_the_etag_follows_who_is_still_shopping(client, household, kitchen):
    org_id, anna, bo, big = _two_shoppers(client, household, kitchen)
    tag = request(client, "GET", LISTS, headers=anna).headers["ETag"]
    same = request(client, "GET", LISTS, headers={**anna, "If-None-Match": tag})
    assert same.status_code == 304

    _finish(client, anna, big, {"inBasket": []})

    after = request(client, "GET", LISTS, headers={**anna, "If-None-Match": tag})
    assert after.status_code == 200 and after.headers["ETag"] != tag


def test_inventory_work_makes_no_shopper_and_a_status_that_adds_one_changes_the_etag(client, household, kitchen):
    org_id, _ = household
    kitchen.plan(org_id, {0: "Gryta"})
    _settle(org_id)
    anna, bo = _member("anna", org_id), _member("bo", org_id)
    big = _list(client, anna)
    tag = request(client, "GET", LISTS, headers=anna).headers["ETag"]

    assert _status(client, bo, big, "Lök", "haveAtHome").status_code == 200
    assert _status(client, bo, big, "Lök", "toBuy").status_code == 200

    assert _shoppers(org_id) == [] and _still(_list(client, anna)) == []
    after_inventory = request(client, "GET", LISTS, headers={**anna, "If-None-Match": tag})
    assert after_inventory.status_code == 304  # nothing the list shows changed

    assert _status(client, bo, big, "Lök", "inBasket").status_code == 200
    assert _status(client, bo, big, "Lök", "haveAtHome").status_code == 200  # still a shopper
    assert _shoppers(org_id) == [("user_member_bo", False)]
    assert request(client, "GET", LISTS, headers={**anna, "If-None-Match": tag}).status_code == 200
