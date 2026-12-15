"""
Extra items end to end (#78), against the database of the local compose stack: a free-text item added to any
list with an id the client chose, checked off, moved, finished and removed, what a rebuild and a clear do to it, and
the writes that race. Every response is checked against openapi/peach.yaml. Every test uses its own household.
"""

# ruff: noqa: F811 (the imported fixtures are used by name)
from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import httpx

from tests.integration.live_api_utils import base_url, request
from tests.integration.test_freezer_planning_flow import client, household, today  # noqa: F401 (fixtures)
from tests.integration.test_shopping_lists_flow import (
    CLEAR,
    LISTS,
    _amounts,
    _at_home,
    _items,
    _lists,
    _query,
    _settle,
    _status,
    _xmin,
    kitchen,  # noqa: F401 (fixture)
)


def _add(client, headers, shopping_list: dict | str, name="Toalettpapper", amount=None, unit=None, **extra):
    list_id = shopping_list if isinstance(shopping_list, str) else shopping_list["id"]
    body = {
        "id": str(uuid.uuid4()),
        "name": name,
        "amount": amount,
        "unit": unit,
        "storeCategoryId": None,
    } | extra
    return request(client, "POST", f"{LISTS}/{list_id}/items", headers=headers, json=body)


def _remove(client, headers, shopping_list: dict | str, item_id: str) -> httpx.Response:
    list_id = shopping_list if isinstance(shopping_list, str) else shopping_list["id"]
    return request(client, "DELETE", f"{LISTS}/{list_id}/items/{item_id}", headers=headers)


def _rows(org_id: str) -> list:
    return _query("SELECT id::text, list_id::text, origin FROM shopping_items WHERE household_id = $1", org_id)


def test_the_operations_need_a_token(client):
    nil = str(uuid.UUID(int=0))
    assert client.post(f"{LISTS}/{nil}/items", json={}).status_code == 401
    assert client.delete(f"{LISTS}/{nil}/items/{nil}").status_code == 401


def test_an_extra_item_is_added_with_the_clients_id_and_a_replay_changes_nothing(client, household, kitchen, today):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta", 15: "Gryta"})
    _settle(org_id)
    big, empty, _ = _lists(client, headers)
    assert empty["items"] == []
    item_id = str(uuid.uuid4())

    created = _add(
        client, headers, empty, "  Toalettpapper ", 8, "pieces", id=item_id, storeCategoryId=kitchen.category
    )

    assert created.status_code == 201, created.text
    assert created.json() == {
        "id": item_id,
        "ingredientId": None,
        "name": "Toalettpapper",
        "amount": 8,
        "unit": "pieces",
        "storeCategoryId": kitchen.category,
        "status": "toBuy",
        "atHomeAmount": None,
        "previouslyBought": False,
    }
    assert _lists(client, headers)[1]["items"] == [created.json()]
    before = _xmin(org_id)
    # A replay answers 200 with what is stored, whatever the body or the list say, and writes nothing.
    again = _add(client, headers, empty, "Annat", 1, "g", id=item_id)
    elsewhere = _add(client, headers, big, "Annat", id=item_id)
    assert (again.status_code, elsewhere.status_code) == (200, 200)
    assert again.json() == elsewhere.json() == created.json()
    assert _xmin(org_id) == before
    # An unknown list is 404, a replay or not.
    assert _add(client, headers, str(uuid.uuid4()), id=item_id).status_code == 404


def test_an_extra_item_with_no_amount_is_listed_until_it_is_bought_and_has_nothing_at_home(
    client, household, kitchen, today
):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta"})
    _settle(org_id)
    big = _lists(client, headers)[0]

    item = _add(client, headers, big, "Tvål").json()
    assert (item["amount"], item["unit"]) == (None, None)
    assert _at_home(client, headers, {"id": big["id"], "items": [item]}, "Tvål", 1).status_code == 422
    assert _status(client, headers, {"id": big["id"], "items": [item]}, "Tvål", "inBasket").status_code == 200
    finished = request(client, "POST", f"{LISTS}/{big['id']}/finish", headers=headers)
    assert finished.status_code == 200
    assert "Tvål" not in _items(finished.json())
    # Bought for good, and no longer listed: a replay still answers, with amount 0 only if it had one.
    replay = _add(client, headers, big, "Tvål", id=item["id"])
    assert replay.status_code == 200 and replay.json()["id"] == item["id"]
    gone = _add(client, headers, big, "Mjölk", 2, "ml")
    request(
        client,
        "PUT",
        f"{LISTS}/{big['id']}/items/{gone.json()['id']}/status",
        headers=headers,
        json={"status": "inBasket"},
    )
    request(client, "POST", f"{LISTS}/{big['id']}/finish", headers=headers)
    replay = _add(client, headers, big, "Mjölk", 2, "ml", id=gone.json()["id"])
    assert replay.status_code == 200 and replay.json()["amount"] == 0


def test_a_bad_extra_item_is_422_and_adds_nothing(client, household, kitchen, today):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta"})
    _settle(org_id)
    big = _lists(client, headers)[0]
    for bad in (
        {"name": "   "},
        {"name": "x" * 101},
        {"amount": 2},
        {"unit": "g"},
        {"amount": 0, "unit": "g"},
        {"amount": -1, "unit": "g"},
        {"amount": 1e12, "unit": "g"},
        {"amount": 1, "unit": "kg"},
        {"storeCategoryId": str(uuid.uuid4())},
    ):
        assert _add(client, headers, big, **bad).status_code == 422, bad
    assert _rows(org_id) and all(row["origin"] != "extra" for row in _rows(org_id))


def test_an_extra_item_works_like_any_item_and_is_never_merged_into_a_row(client, household, kitchen, today):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta", 8: "Gryta"})
    _settle(org_id)
    big, week_2 = _lists(client, headers)
    extra = _add(client, headers, week_2, "Lök", 300, "g").json()

    # Moved to the big list, which has a Lök row of its own: it keeps its id and is a row of its own there.
    moved = request(
        client,
        "POST",
        f"{LISTS}/{week_2['id']}/items/{extra['id']}/move",
        headers=headers,
        json={"toListId": big["id"]},
    )
    assert moved.status_code == 200, moved.text
    on_big = [item for item in moved.json()["items"] if item["name"] == "Lök"]
    assert sorted(item["ingredientId"] is None for item in on_big) == [False, True]
    assert extra["id"] in [item["id"] for item in on_big]

    # Status and at-home work; confirm inventory takes what is at home off it for good.
    path = f"{LISTS}/{big['id']}/items/{extra['id']}"
    assert (
        request(client, "PUT", f"{path}/at-home", headers=headers, json={"amount": 100}).json()["atHomeAmount"] == 100
    )
    assert request(client, "PUT", f"{path}/at-home", headers=headers, json={"amount": 301}).status_code == 422
    confirmed = request(client, "POST", f"{LISTS}/confirm-inventory", headers=headers)
    assert next(item for item in confirmed.json()[0]["items"] if item["id"] == extra["id"])["amount"] == 200
    # A rebuild never touches it.
    _settle(org_id)
    again = next(item for item in _lists(client, headers)[0]["items"] if item["id"] == extra["id"])
    assert again["amount"] == 200


def test_only_an_extra_item_can_be_removed_and_removing_does_not_finish_the_list(client, household, kitchen, today):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta", 15: "Gryta"})
    _settle(org_id)
    big, empty, _ = _lists(client, headers)
    extra = _add(client, headers, empty, "Tvål").json()

    on_recipe = request(client, "DELETE", f"{LISTS}/{big['id']}/items/{_items(big)['Lök']['id']}", headers=headers)
    assert on_recipe.status_code == 409 and on_recipe.json()["code"] == "notExtraItem"
    assert _remove(client, headers, big, extra["id"]).status_code == 404  # on another list
    assert _remove(client, headers, empty, str(uuid.uuid4())).status_code == 404
    assert _remove(client, headers, str(uuid.uuid4()), extra["id"]).status_code == 404

    assert _remove(client, headers, empty, extra["id"]).status_code == 204
    emptied = _lists(client, headers)[1]
    assert emptied["items"] == [] and emptied["finished"] is False
    assert _remove(client, headers, empty, extra["id"]).status_code == 404
    # Adding to a finished list makes it not finished.
    got = _add(client, headers, big, "Pasta", 100, "g").json()
    request(
        client, "PUT", f"{LISTS}/{big['id']}/items/{got['id']}/status", headers=headers, json={"status": "inBasket"}
    )
    for name in list(_items(big)):
        _status(client, headers, big, name, "inBasket")
    request(client, "POST", f"{LISTS}/{big['id']}/finish", headers=headers)
    assert _lists(client, headers)[0]["finished"] is True
    assert _add(client, headers, big, "Kaffe").status_code == 201
    assert _lists(client, headers)[0]["finished"] is False


# ───────── A rebuild and a clear ─────────


def test_a_rebuild_with_extra_items_present_writes_nothing(client, household, kitchen, today):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta", 8: "Soppa"})
    _settle(org_id)
    big, week_2 = _lists(client, headers)
    assert _add(client, headers, big, "Tvål").status_code == 201
    assert _add(client, headers, week_2, "Mjölk", 2, "ml").status_code == 201
    before = _xmin(org_id)

    for _ in range(3):
        _settle(org_id)

    assert _xmin(org_id) == before


def test_a_clear_keeps_the_lists_that_hold_extra_items_and_a_new_plan_takes_the_big_lists_extras(
    client, household, kitchen, today
):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta", 8: "Soppa"})
    _settle(org_id)
    big, week_2, *_ = _lists(client, headers)
    on_big = _add(client, headers, big, "Tvål").json()
    on_week = _add(client, headers, week_2, "Tomater", 2, "pieces").json()
    assert _status(client, headers, {"id": big["id"], "items": [on_big]}, "Tvål", "inBasket").status_code == 200

    assert request(client, "POST", CLEAR, headers=headers).status_code == 200

    # The plan's rows went with the plan; the two lists stay as they were, with their extras (ids and state kept).
    kept = _lists(client, headers)
    assert [(item["id"], item["planId"], item["kind"]) for item in kept] == [
        (big["id"], None, "big"),
        (week_2["id"], None, "perishables"),
    ]
    assert [item["name"] for item in kept[0]["items"]] == ["Tvål"] and kept[0]["items"][0]["status"] == "inBasket"
    assert kept[0]["items"][0]["id"] == on_big["id"] and kept[1]["items"][0]["id"] == on_week["id"]
    before = _xmin(org_id)
    _settle(org_id)
    assert _xmin(org_id) == before

    # A new plan: its own big list takes the old big list's extra items, with their ids and state.
    plan_id = kitchen.plan(org_id, {1: "Soppa", 9: "Soppa"})
    _settle(org_id)
    lists = _lists(client, headers)
    new_big = lists[0]
    assert new_big["kind"] == "big" and new_big["planId"] == str(plan_id) and new_big["id"] != big["id"]
    tvål = _items(new_big)["Tvål"]
    assert (tvål["id"], tvål["status"]) == (on_big["id"], "inBasket")
    assert sum(item["kind"] == "big" for item in lists) == 1
    # The weekly list is the plan's now when its day is one of the plan's, with the extra item still on it.
    assert any(item["id"] == week_2["id"] and "Tomater" in _items(item) for item in lists)


def test_an_emptied_list_that_was_kept_goes_at_the_next_rebuild(client, household, kitchen, today):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta"})
    _settle(org_id)
    big = _lists(client, headers)[0]
    extra = _add(client, headers, big, "Tvål").json()
    assert request(client, "POST", CLEAR, headers=headers).status_code == 200
    assert [item["id"] for item in _lists(client, headers)] == [big["id"]]

    assert _remove(client, headers, big, extra["id"]).status_code == 204
    _settle(org_id)

    assert _lists(client, headers) == []
    assert _rows(org_id) == []


def test_a_hand_added_dinners_list_keeps_its_extra_items_when_the_dinner_is_removed(client, household, kitchen, today):
    org_id, headers = household
    day = (today + timedelta(days=2)).isoformat()
    path = f"/api/v1/plans/days/{day}/dinner"
    resp = request(client, "PUT", path, headers=headers, json={"recipeId": kitchen.recipes["Gryta"]})
    assert resp.status_code == 200, resp.text
    (hand,) = _lists(client, headers)
    extra = _add(client, headers, hand, "Tvål").json()

    assert request(client, "DELETE", path, headers=headers).status_code == 200
    _settle(org_id)

    (kept,) = _lists(client, headers)
    assert kept["id"] == hand["id"] and [item["id"] for item in kept["items"]] == [extra["id"]]


# ───────── Writes that race ─────────


def test_the_same_id_added_at_once_is_added_once(client, household, kitchen, today):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta", 8: "Gryta"})
    _settle(org_id)
    big, week_2 = _lists(client, headers)
    item_id = str(uuid.uuid4())

    def add(n: int) -> int:
        with httpx.Client(base_url=base_url(), timeout=60.0) as other:
            return _add(other, headers, big if n % 2 else week_2, id=item_id).status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        codes = list(pool.map(add, range(16)))

    assert sorted(codes) == [200] * 15 + [201], codes
    assert [row["id"] for row in _rows(org_id) if row["origin"] == "extra"] == [item_id]


def test_adds_removes_moves_and_rebuilds_at_once_end_consistent_without_a_deadlock(client, household, kitchen, today):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta", 8: "Gryta", 15: "Soppa"})
    _settle(org_id)
    big, week_2, week_3 = _lists(client, headers)
    ids = [str(uuid.uuid4()) for _ in range(12)]
    targets = [big, week_2, week_3]

    def work(n: int) -> int:
        item_id, target = ids[n % 12], targets[n % 3]
        with httpx.Client(base_url=base_url(), timeout=60.0) as other:
            match n % 5:
                case 0 | 1:
                    return _add(other, headers, target, f"Sak {n % 12}", id=item_id).status_code
                case 2:
                    return _remove(other, headers, targets[(n // 2) % 3], item_id).status_code
                case 3:
                    return request(
                        other,
                        "POST",
                        f"{LISTS}/{target['id']}/items/{item_id}/move",
                        headers=headers,
                        json={"toListId": targets[(n + 1) % 3]["id"]},
                    ).status_code
                case _:
                    _settle(org_id)
                    return 200

    with ThreadPoolExecutor(max_workers=8) as pool:
        codes = list(pool.map(work, range(120)))

    # Items race each other, so a 404 (gone or elsewhere) or a 422 (a move to its own list) is fine; a 500 is not.
    assert set(codes) <= {200, 201, 204, 404, 422}, codes
    final = _lists(client, headers)
    assert [item["id"] for item in final] == [big["id"], week_2["id"], week_3["id"]]
    # No extra item twice, none on two lists, and the plan's Lök is still 600 g in all.
    extras = [item["id"] for shopping_list in final for item in shopping_list["items"] if item["ingredientId"] is None]
    assert len(extras) == len(set(extras))
    assert sum(_amounts(item).get("Lök", 0) for item in final) == 600
    _settle(org_id)
    assert _lists(client, headers) == final


def test_an_add_racing_a_clear_and_rebuild_loses_no_extra_item_it_answered_for(client, household, kitchen, today):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta", 8: "Gryta"})
    _settle(org_id)
    big, week_2 = _lists(client, headers)
    added: list[str] = []

    def add(n: int) -> int:
        with httpx.Client(base_url=base_url(), timeout=60.0) as other:
            resp = _add(other, headers, big if n % 2 else week_2, f"Sak {n}")
            if resp.status_code == 201:
                added.append(resp.json()["id"])
            return resp.status_code

    def clear_and_settle(_: int) -> int:
        with httpx.Client(base_url=base_url(), timeout=60.0) as other:
            code = request(other, "POST", CLEAR, headers=headers).status_code
        _settle(org_id)
        return code

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(add, n) for n in range(20)] + [pool.submit(clear_and_settle, 0)]
        codes = [future.result() for future in futures]

    # An add either lands on the list before the clear (and is kept) or finds it gone (404): never a 500, never lost.
    assert set(codes) <= {200, 201, 404}, codes
    _settle(org_id)
    kept = {item["id"] for shopping_list in _lists(client, headers) for item in shopping_list["items"]}
    assert kept == set(added)
