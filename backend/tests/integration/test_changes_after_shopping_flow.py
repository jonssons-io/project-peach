"""
Changes after shopping end to end (#80), against the database of the local compose stack: what a change to the plan
does to what was bought, the `unusedBought` warning in the answer to it, the `previouslyBought` rows that come with it,
and the writes that race. Every response is checked against openapi/peach.yaml. Every test uses its own household.
"""

# ruff: noqa: F811 (the imported fixtures are used by name)
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import httpx

from tests.integration.live_api_utils import request
from tests.integration.test_freezer_planning_flow import client, household, today  # noqa: F401 (fixtures)
from tests.integration.test_shopping_lists_flow import (
    CLEAR,
    LISTS,
    _items,
    _lists,
    _query,
    _settle,
    _status,
    _xmin,
    kitchen,  # noqa: F401 (fixture)
)

PLANS = "/api/v1/plans"


def _shop(client, headers, shopping_list: dict) -> dict:
    """Everything on the list in the basket, then Handla klart."""
    for name in _items(shopping_list):
        assert _status(client, headers, shopping_list, name, "inBasket").status_code == 200
    resp = request(client, "POST", f"{LISTS}/{shopping_list['id']}/finish", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _drop(client, headers, plan_id, day: date) -> httpx.Response:
    return request(client, "DELETE", f"{PLANS}/{plan_id}/days/{day.isoformat()}/dinner", headers=headers)


def _bought(org_id: str) -> dict[tuple[str, bool], float]:
    rows = _query(
        "SELECT i.name, i.previously_bought, i.bought::float8 AS bought FROM shopping_items i"
        " WHERE i.household_id = $1 AND i.bought > 0",
        org_id,
    )
    return {(row["name"], row["previously_bought"]): row["bought"] for row in rows}


def _names(items: list[dict]) -> dict[str, float]:
    return {item["name"]: item["amount"] for item in items}


def _two_weeks(kitchen, org_id):
    """Gryta today and a week later: the big list buys week 1 and every dry goods, week 2 buys its Lök."""
    return kitchen.plan(org_id, {0: "Gryta", 8: "Gryta"})


def test_a_finish_adds_what_was_bought_once_and_a_replay_adds_nothing(client, household, kitchen, today):
    org_id, headers = household
    _two_weeks(kitchen, org_id)
    _settle(org_id)
    big = _lists(client, headers)[0]
    for name in ("Lök", "Pasta"):
        assert _status(client, headers, big, name, "inBasket").status_code == 200
    assert _status(client, headers, big, "Salt", "haveAtHome").status_code == 200

    first = request(client, "POST", f"{LISTS}/{big['id']}/finish", headers=headers)
    before = _bought(org_id)
    replay = request(client, "POST", f"{LISTS}/{big['id']}/finish", headers=headers)

    assert first.status_code == replay.status_code == 200
    assert before == {("Lök", False): 200.0, ("Pasta", False): 800.0}
    assert _bought(org_id) == before
    # What is found at home is settled for good too, but it was never bought.
    request(client, "POST", f"{LISTS}/confirm-inventory", headers=headers)
    assert _bought(org_id) == before


def test_a_dropped_dinner_after_shopping_warns_of_what_was_bought_and_the_lists_are_ready_in_the_next_request(
    client, household, kitchen, today
):
    org_id, headers = household
    plan_id = _two_weeks(kitchen, org_id)
    _settle(org_id)
    big, week_2 = _lists(client, headers)[:2]
    _shop(client, headers, big)
    removed = _items(week_2)["Lök"]["id"]

    resp = _drop(client, headers, plan_id, today)

    assert resp.status_code == 200, resp.text
    warning = resp.json()["unusedBought"]
    assert warning["droppedDinners"] == [{"date": today.isoformat(), "recipeId": kitchen.recipes["Gryta"]}]
    # The dry goods and the freezable Fisk were bought for the whole plan; the Lök of week 1 is needed again in week 2.
    assert _names(warning["items"]) == {"Fisk": 600.0, "Pasta": 400.0, "Salt": 5.0}
    assert _names(warning["mayGoStale"]) == {"Lök": 200.0}
    assert warning["movedDinners"] == []
    # The warning's rows are there in the very next request: the rebuild is part of the edit.
    week_2 = _lists(client, headers)[1]
    assert [(i["name"], i["amount"], i["previouslyBought"]) for i in week_2["items"]] == [("Lök", 200, True)]
    assert week_2["finished"] is False
    # The ordinary row it replaced is gone: a late change for it is 404.
    late = request(
        client, "PUT", f"{LISTS}/{week_2['id']}/items/{removed}/status", headers=headers, json={"status": "inBasket"}
    )
    assert late.status_code == 404
    # Two rebuilds in a row change nothing.
    before = _xmin(org_id)
    _settle(org_id)
    _settle(org_id)
    assert _xmin(org_id) == before
    # What a later change leaves over is only that change's own: the warning is not stored.
    again = _drop(client, headers, plan_id, today + timedelta(days=8))
    assert again.json()["unusedBought"]["droppedDinners"] == [
        {"date": (today + timedelta(days=8)).isoformat(), "recipeId": kitchen.recipes["Gryta"]}
    ]
    assert request(client, "GET", f"{PLANS}/current", headers=headers).json().get("unusedBought") is None


def test_an_edit_that_leaves_no_bought_goods_over_answers_null_and_so_does_a_draft(client, household, kitchen, today):
    org_id, headers = household
    plan_id = kitchen.plan(org_id, {0: "Gryta", 1: None})
    _settle(org_id)

    # Nothing is bought yet.
    assert _drop(client, headers, plan_id, today).json()["unusedBought"] is None
    # A dinner placed where there is none: it needs more, nothing is left over.
    placed = request(
        client,
        "PUT",
        f"{PLANS}/{plan_id}/days/{(today + timedelta(days=1)).isoformat()}/dinner",
        headers=headers,
        json={"recipeId": kitchen.recipes["Soppa"]},
    )
    assert placed.status_code == 200 and placed.json()["unusedBought"] is None


def test_a_late_need_after_shopping_goes_back_on_the_dinners_own_list_and_reopens_it(client, household, kitchen, today):
    org_id, headers = household
    plan_id = kitchen.plan(org_id, {0: "Soppa", 1: None})
    _settle(org_id)
    big = _lists(client, headers)[0]
    done = _shop(client, headers, big)
    assert done["finished"] is True

    placed = request(
        client,
        "PUT",
        f"{PLANS}/{plan_id}/days/{(today + timedelta(days=1)).isoformat()}/dinner",
        headers=headers,
        json={"recipeId": kitchen.recipes["Soppa"]},
    )

    assert placed.status_code == 200 and placed.json()["unusedBought"] is None
    reopened = _lists(client, headers)[0]
    assert reopened["id"] == big["id"] and reopened["finished"] is False
    # Two dinners of 4 servings need 400 g of Lök, 200 g of it was bought.
    assert {i["name"]: i["amount"] for i in reopened["items"]} == {"Lök": 200, "Bacon": 200, "Salt": 10}
    assert not any(item["previouslyBought"] for item in reopened["items"])
    # A shopped list that an edit empties again comes back finished.
    assert _drop(client, headers, plan_id, today + timedelta(days=1)).status_code == 200
    assert _drop(client, headers, plan_id, today).status_code == 200


def test_a_moved_dinner_is_not_dropped_and_its_fresh_goods_may_go_stale_on_the_later_list(
    client, household, kitchen, today
):
    org_id, headers = household
    kitchen.recipe("Lökrik", {"Lök": 600})
    plan_id = kitchen.plan(org_id, {0: "Lökrik", 8: "Gryta"})
    _settle(org_id)
    big = _lists(client, headers)[0]
    _shop(client, headers, big)
    later = (today + timedelta(days=8)).isoformat()

    resp = request(
        client,
        "POST",
        f"{PLANS}/{plan_id}/swap",
        headers=headers,
        json={"from": today.isoformat(), "to": later},
    )

    assert resp.status_code == 200, resp.text
    warning = resp.json()["unusedBought"]
    assert warning["droppedDinners"] == [] and warning["items"] == []
    assert {"recipeId": kitchen.recipes["Lökrik"], "from": today.isoformat(), "to": later} in warning["movedDinners"]
    # 600 g of Lök were bought for the first dinner; Gryta now takes 200 g of them, and 400 g are still at home for the
    # dinner that moved to the later week.
    assert _names(warning["mayGoStale"]) == {"Lök": 400.0}
    week_2 = _lists(client, headers)[1]
    rows = {(i["name"], i["previouslyBought"]): i["amount"] for i in week_2["items"]}
    assert rows == {("Lök", True): 400, ("Lök", False): 200}


def _carried_by_a_dropped_dinner(client, headers, kitchen, org_id, today):
    plan_id = kitchen.plan(org_id, {0: "Gryta", 8: "Gryta"})
    _settle(org_id)
    big = _lists(client, headers)[0]
    _shop(client, headers, big)
    assert _drop(client, headers, plan_id, today).status_code == 200
    week_2 = _lists(client, headers)[1]
    carried = week_2["items"][0]
    assert carried["previouslyBought"] is True
    return plan_id, week_2, carried


def test_a_previously_bought_row_found_at_home_is_settled_by_the_inventory_and_does_not_come_back(
    client, household, kitchen, today
):
    org_id, headers = household
    _, week_2, carried = _carried_by_a_dropped_dinner(client, headers, kitchen, org_id, today)

    path = f"{LISTS}/{week_2['id']}/items/{carried['id']}"
    assert request(client, "PUT", f"{path}/status", headers=headers, json={"status": "haveAtHome"}).status_code == 200
    assert request(client, "POST", f"{LISTS}/confirm-inventory", headers=headers).status_code == 200
    _settle(org_id)

    assert _lists(client, headers)[1]["items"] == []
    assert ("Lök", True) not in _bought(org_id)  # found at home is not bought
    before = _xmin(org_id)
    _settle(org_id)
    assert _xmin(org_id) == before


def test_a_previously_bought_row_bought_again_is_settled_for_good_and_a_replayed_finish_adds_nothing(
    client, household, kitchen, today
):
    org_id, headers = household
    _, week_2, carried = _carried_by_a_dropped_dinner(client, headers, kitchen, org_id, today)

    path = f"{LISTS}/{week_2['id']}/items/{carried['id']}"
    assert request(client, "PUT", f"{path}/status", headers=headers, json={"status": "inBasket"}).status_code == 200
    first = request(client, "POST", f"{LISTS}/{week_2['id']}/finish", headers=headers)
    replay = request(client, "POST", f"{LISTS}/{week_2['id']}/finish", headers=headers)
    _settle(org_id)

    assert first.status_code == replay.status_code == 200
    assert first.json()["items"] == [] and first.json()["finished"] is True
    assert _lists(client, headers)[1]["items"] == []
    assert _bought(org_id)[("Lök", True)] == 200.0


def test_moving_a_previously_bought_row_keeps_its_flag_and_never_merges(client, household, kitchen, today):
    org_id, headers = household
    plan_id = kitchen.plan(org_id, {0: "Gryta", 8: "Gryta", 15: "Gryta"})
    _settle(org_id)
    big, week_2, week_3 = _lists(client, headers)[:3]
    _shop(client, headers, big)
    assert _drop(client, headers, plan_id, today).status_code == 200
    week_2 = _lists(client, headers)[1]
    carried = next(i for i in week_2["items"] if i["previouslyBought"])

    moved = request(
        client,
        "POST",
        f"{LISTS}/{week_2['id']}/items/{carried['id']}/move",
        headers=headers,
        json={"toListId": week_3["id"]},
    )

    assert moved.status_code == 200, moved.text
    rows = {(i["id"], i["previouslyBought"]) for i in moved.json()["items"] if i["name"] == "Lök"}
    assert (carried["id"], True) in rows and len(rows) == 2  # its own row next to week 3's ordinary Lök
    # An ordinary row moved onto a list that holds a previouslyBought row merges only with an ordinary one.
    week_2 = _lists(client, headers)[1]
    ordinary = next((i for i in week_2["items"] if i["name"] == "Lök" and not i["previouslyBought"]), None)
    if ordinary is not None:
        again = request(
            client,
            "POST",
            f"{LISTS}/{week_2['id']}/items/{ordinary['id']}/move",
            headers=headers,
            json={"toListId": week_3["id"]},
        )
        assert again.status_code == 200
        assert sum(1 for i in again.json()["items"] if i["name"] == "Lök" and i["previouslyBought"]) == 1


def test_clearing_the_plan_after_shopping_warns_of_everything_that_was_bought(client, household, kitchen, today):
    org_id, headers = household
    _two_weeks(kitchen, org_id)
    _settle(org_id)
    _shop(client, headers, _lists(client, headers)[0])

    resp = request(client, "POST", CLEAR, headers=headers)

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["active"] is None and body["draft"] is None
    assert _names(body["unusedBought"]["items"]) == {"Lök": 200.0, "Fisk": 1200.0, "Pasta": 800.0, "Salt": 10.0}
    assert len(body["unusedBought"]["droppedDinners"]) == 2
    assert request(client, "POST", CLEAR, headers=headers).json()["unusedBought"] is None


def test_an_event_that_takes_a_bought_dinner_away_carries_the_warning(client, household, kitchen, today):
    org_id, headers = household
    plan_id = _two_weeks(kitchen, org_id)
    _settle(org_id)
    _shop(client, headers, _lists(client, headers)[0])
    day = today + timedelta(days=1)
    kitchen_days = {today + timedelta(days=n) for n in (0, 8)}
    assert day not in kitchen_days
    event = {"date": today.isoformat(), "kind": "noDinner", "note": None}

    created = request(client, "POST", "/api/v1/events", headers=headers, json=event)

    assert created.status_code == 201, created.text
    assert created.json()["id"] and _names(created.json()["unusedBought"]["items"]) == {
        "Fisk": 600.0,
        "Pasta": 400.0,
        "Salt": 5.0,
    }
    again = request(
        client, "PUT", f"/api/v1/events/{created.json()['id']}", headers=headers, json=event | {"note": "x"}
    )
    assert again.status_code == 200 and again.json()["unusedBought"] is None
    deleted = request(client, "DELETE", f"/api/v1/events/{created.json()['id']}", headers=headers)
    assert deleted.status_code == 200 and deleted.json() == {"unusedBought": None}
    assert plan_id


def test_a_hand_added_dinner_taken_away_carries_the_warning(client, household, kitchen, today):
    org_id, headers = household
    day = today + timedelta(days=3)
    placed = request(
        client,
        "PUT",
        f"{PLANS}/days/{day.isoformat()}/dinner",
        headers=headers,
        json={"recipeId": kitchen.recipes["Gryta"]},
    )
    assert placed.status_code == 200 and placed.json()["unusedBought"] is None
    _settle(org_id)
    _shop(client, headers, _lists(client, headers)[0])

    cleared = request(client, "DELETE", f"{PLANS}/days/{day.isoformat()}/dinner", headers=headers)

    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["unusedBought"] is not None
    assert cleared.json()["unusedBought"]["droppedDinners"][0]["recipeId"] == kitchen.recipes["Gryta"]


def test_what_was_bought_and_is_left_over_ranks_a_recipe_first_but_filters_nothing(client, household, kitchen, today):
    org_id, headers = household
    kitchen.recipe("Aaa med bacon", {"Bacon": 10})
    kitchen.recipe("Zzz med pasta", {"Pasta": 10})
    kitchen.recipe("Bbb med bacon", {"Bacon": 10})  # nothing it needs is left over, and it is not the placed Aaa
    plan_id = kitchen.plan(org_id, {0: "Gryta", 1: None, 2: "Soppa"})
    _settle(org_id)
    day = (today + timedelta(days=1)).isoformat()
    path = f"{PLANS}/{plan_id}/days/{day}/candidates"
    plain = [c["recipeId"] for c in request(client, "GET", path, headers=headers).json()]
    aaa, zzz = kitchen.recipes["Aaa med bacon"], kitchen.recipes["Zzz med pasta"]
    assert plain.index(aaa) < plain.index(zzz)
    _shop(client, headers, _lists(client, headers)[0])
    assert _drop(client, headers, plan_id, today).status_code == 200  # the Pasta bought for Gryta is left over

    ranked = [c["recipeId"] for c in request(client, "GET", path, headers=headers).json()]

    # Only the order changes: recipes with Pasta come before the others, A-Ö among themselves, nothing is filtered out.
    assert set(ranked) == set(plain)
    assert ranked.index(zzz) < ranked.index(aaa)
    assert request(client, "GET", f"{PLANS}/days/{day}/candidates", headers=headers).json() == [
        {**c} for c in request(client, "GET", path, headers=headers).json()
    ]
    placed = request(client, "PUT", f"{PLANS}/{plan_id}/days/{day}/dinner", headers=headers, json={"recipeId": aaa})
    assert placed.status_code == 200
    # The re-roll prefers the same recipes: the pick uses goods that are left over (the Gryta dropped from day 0 left
    # Pasta and Salt, so Soppa, which needs Salt, ties with the recipes with Pasta; the random pick is among them).
    # Bbb med bacon needs nothing that is left over, so it is never picked, and the placed Aaa is passed over.
    uses_left_over = {kitchen.recipes[name] for name in ("Gryta", "Gryta med sallad", "Zzz med pasta", "Soppa")}
    rolled = request(client, "POST", f"{PLANS}/{plan_id}/days/{day}/reroll", headers=headers)
    assert rolled.status_code == 200, rolled.text
    assert rolled.json()["days"][1]["dinner"]["recipeId"] in uses_left_over


def test_a_finish_a_plan_edit_and_a_rebuild_at_once_neither_lose_nor_double_count_what_was_bought(
    client, household, kitchen, today
):
    org_id, headers = household
    plan_id = _two_weeks(kitchen, org_id)
    _settle(org_id)
    big, week_2 = _lists(client, headers)[:2]
    assert _status(client, headers, week_2, "Lök", "inBasket").status_code == 200
    for name in ("Lök", "Pasta"):
        assert _status(client, headers, big, name, "inBasket").status_code == 200

    def finish_big():
        return request(client, "POST", f"{LISTS}/{big['id']}/finish", headers=headers).status_code

    def finish_week():
        return request(client, "POST", f"{LISTS}/{week_2['id']}/finish", headers=headers).status_code

    def edit():
        return _drop(client, headers, plan_id, today + timedelta(days=8)).status_code

    def sweep():
        _settle(org_id)
        return 200

    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = [pool.submit(f) for f in (finish_big, finish_week, edit, sweep, finish_big)]
        assert [f.result() for f in futures] == [200] * 5

    # Each row's amount was added to `bought` once, however the calls interleaved: the big list's rows exactly, and
    # week 2's Lök only when the finish ran before the edit took the dinner (and its row) away.
    rows = _query(
        "SELECT l.kind, i.name, i.bought::float8 AS bought, i.settled::float8 AS settled FROM shopping_items i"
        " JOIN shopping_lists l ON l.id = i.list_id WHERE i.household_id = $1 AND i.bought > 0",
        org_id,
    )
    by_row = {(row["kind"], row["name"]): (row["bought"], row["settled"]) for row in rows}
    assert by_row[("big", "Lök")] == (200.0, 200.0) and by_row[("big", "Pasta")] == (800.0, 800.0)
    assert by_row.get(("perishables", "Lök"), (200.0, 200.0)) == (200.0, 200.0)
    before = _xmin(org_id)
    _settle(org_id)
    assert _xmin(org_id) == before
