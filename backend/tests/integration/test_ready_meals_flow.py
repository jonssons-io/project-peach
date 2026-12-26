"""Ready-made meals in the planner end to end, against the database of the local compose stack (#239): when the planner
gives a day boxes from the freezer, what such a day looks like, how every edit frees them, who can't touch a reserved
box, a plan merge, and the races. Every response is checked against openapi/peach.yaml. Every test uses its own
household."""

import asyncio
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import asyncpg
import httpx
import pytest

from app.weekdays import WEEKDAYS
from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request
from tests.integration.test_leftover_days_flow import Kitchen, _boxes, _days, _dinner, _put_dinner
from tests.integration.test_plans_flow import _put_settings, _query
from tests.integration.test_slot_picker_flow import _waiting_on_a_lock
from tests.integration.test_stash_deduction_flow import _settle

MEALS = "/api/v1/freezer-meals"
EVENTS = "/api/v1/events"
CURRENT = "/api/v1/plans/current"


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture
def household(local_jwt_secret) -> tuple[str, dict[str, str]]:
    org_id = f"org_it_{uuid.uuid4().hex}"
    return org_id, {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_ready', org_id)}"}


@pytest.fixture(scope="module")
def today() -> date:
    return _query("SELECT (now() AT TIME ZONE 'Europe/Stockholm')::date")[0][0]


def _box(client, headers, recipe_id: str, servings: int) -> str:
    resp = request(client, "POST", MEALS, headers=headers, json={"recipeId": recipe_id, "servings": servings})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _limit(client, headers, day: date, minutes: int = 10) -> dict:
    resp = request(
        client,
        "POST",
        EVENTS,
        headers=headers,
        json={"date": day.isoformat(), "kind": "limitedTime", "note": None, "maxMinutes": minutes},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _weekday_limit(client, headers, day: date, minutes: int | None) -> None:
    """The household's cooking time limit on the weekday of `day`: a limit no recipe fits makes it an empty day."""
    limits = request(client, "GET", "/api/v1/settings", headers=headers).json()["maxCookingMinutes"]
    _put_settings(client, headers, maxCookingMinutes=limits | {WEEKDAYS[day.weekday()]: minutes})


def _planned_for(client, headers) -> dict[str, str | None]:
    return {box["id"]: box["plannedFor"] for box in _boxes(client, headers)}


def _current(client, headers) -> dict:
    resp = request(client, "GET", CURRENT, headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()["draft"]


def _reroll(client, headers, plan: dict, day: date) -> httpx.Response:
    return request(client, "POST", f"/api/v1/plans/{plan['id']}/days/{day.isoformat()}/reroll", headers=headers)


def _clear(client, headers, plan: dict, day: date) -> httpx.Response:
    return request(client, "DELETE", f"/api/v1/plans/{plan['id']}/days/{day.isoformat()}/dinner", headers=headers)


def _swap(client, headers, plan: dict, source: date, target: date) -> httpx.Response:
    return request(
        client,
        "POST",
        f"/api/v1/plans/{plan['id']}/swap",
        headers=headers,
        json={"from": source.isoformat(), "to": target.isoformat()},
    )


@pytest.fixture
def stocked(client, household, today):
    """A kitchen with a slow freezable recipe (60 minutes), two boxes of it, a limited-time day (10 minutes) it
    can't fill, and a draft of three days from tomorrow. Returns the kitchen, the boxes, the days and the plan."""
    _, headers = household
    kitchen = Kitchen(client, headers)
    lasagne = kitchen.recipe("Lasagne", freezable=True, minutes=60)
    older = _box(client, headers, lasagne, 4)
    newer = _box(client, headers, lasagne, 4)
    first = today + timedelta(days=1)
    days = [first + timedelta(days=offset) for offset in range(3)]
    _limit(client, headers, days[1])
    plan = kitchen.start(first, 3)
    return kitchen, (older, newer), days, plan


# ───────── The proposal ─────────


def test_a_limited_time_day_no_recipe_fits_eats_the_oldest_box_that_covers_it(client, household, stocked):
    _, headers = household
    kitchen, (older, newer), days, plan = stocked

    freezer_day = _dinner(plan, days[1])

    assert freezer_day["recipeId"] == kitchen.recipes["Lasagne"]
    assert freezer_day["recipeName"] == "Lasagne"
    assert freezer_day["servings"] == 4
    assert [portion["mealId"] for portion in freezer_day["fromFreezer"]] == [older]
    assert (freezer_day["packs"], freezer_day["side"], freezer_day["extra"], freezer_day["leftoversOf"]) == (
        [],
        None,
        None,
        None,
    )
    assert _days(plan)[days[1].isoformat()]["noSuitableOption"] is None
    assert _days(plan)[days[1].isoformat()]["brokenRules"] == []
    assert _planned_for(client, headers) == {older: days[1].isoformat(), newer: None}
    # The days around it cook as usual: the recipe fits them, so the freezer isn't touched.
    for day in (days[0], days[2]):
        assert _dinner(plan, day)["fromFreezer"] == []
        assert _dinner(plan, day)["recipeId"] == kitchen.recipes["Lasagne"]
        assert _dinner(plan, day)["packs"] == []


def test_the_choice_is_kept_on_later_reads_and_edits_of_other_days(client, household, stocked):
    _, headers = household
    _, (older, _), days, plan = stocked

    assert _current(client, headers) == plan
    edited = _clear(client, headers, plan, days[2])
    assert edited.status_code == 200, edited.text
    assert [portion["mealId"] for portion in _dinner(edited.json(), days[1])["fromFreezer"]] == [older]
    assert _planned_for(client, headers)[older] == days[1].isoformat()


def test_a_day_a_recipe_fits_gets_the_recipe_even_with_boxes_and_a_limited_time_event(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers)
    lasagne = kitchen.recipe("Lasagne", freezable=True, minutes=20)
    _box(client, headers, lasagne, 4)
    day = today + timedelta(days=1)
    _limit(client, headers, day, minutes=30)

    plan = kitchen.start(day, 1)

    assert _dinner(plan, day)["fromFreezer"] == []
    assert _dinner(plan, day)["recipeId"] == lasagne


def test_boxes_that_dont_cover_the_day_leave_it_flagged(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers)
    lasagne = kitchen.recipe("Lasagne", freezable=True, minutes=60)
    _box(client, headers, lasagne, 3)
    day = today + timedelta(days=1)
    _limit(client, headers, day)

    plan = kitchen.start(day, 1)

    assert _dinner(plan, day) is None
    assert _days(plan)[day.isoformat()]["noSuitableOption"] == {
        "reasons": [{"rule": "limitedTime", "maxMinutes": 10, "side": None}]
    }
    assert _planned_for(client, headers).popitem()[1] is None


def test_the_fewest_boxes_win_and_then_the_oldest(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers)
    lasagne = kitchen.recipe("Lasagne", freezable=True, minutes=60)
    small = _box(client, headers, lasagne, 2)
    _box(client, headers, lasagne, 2)
    big = _box(client, headers, lasagne, 4)
    day = today + timedelta(days=1)
    _limit(client, headers, day)

    plan = kitchen.start(day, 1)

    assert [portion["mealId"] for portion in _dinner(plan, day)["fromFreezer"]] == [big]
    assert _planned_for(client, headers)[small] is None


def test_several_boxes_are_used_when_one_doesnt_cover_the_day(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers)
    lasagne = kitchen.recipe("Lasagne", freezable=True, minutes=60)
    first = _box(client, headers, lasagne, 3)
    second = _box(client, headers, lasagne, 3)
    day = today + timedelta(days=1)
    _limit(client, headers, day)

    plan = kitchen.start(day, 1)

    dinner = _dinner(plan, day)
    assert [portion["mealId"] for portion in dinner["fromFreezer"]] == [first, second]
    assert dinner["servings"] == 6


def test_boxes_an_event_reserved_or_a_plan_will_freeze_are_not_used(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers, alwaysMakeLeftovers=False)
    lasagne = kitchen.recipe("Lasagne", freezable=True, minutes=60)
    reserved = _box(client, headers, lasagne, 4)
    day = today + timedelta(days=2)
    resp = request(
        client,
        "POST",
        EVENTS,
        headers=headers,
        json={
            "date": (day + timedelta(days=3)).isoformat(),
            "kind": "needLeftovers",
            "note": None,
            "source": {"from": "freezer", "mealIds": [reserved]},
        },
    )
    assert resp.status_code == 201, resp.text
    _limit(client, headers, day)

    plan = kitchen.start(day, 1)

    assert _dinner(plan, day) is None
    assert _days(plan)[day.isoformat()]["noSuitableOption"] is not None


def test_a_box_goes_to_one_day_only(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers)
    lasagne = kitchen.recipe("Lasagne", freezable=True, minutes=60)
    only = _box(client, headers, lasagne, 4)
    first = today + timedelta(days=1)
    _limit(client, headers, first)
    _limit(client, headers, first + timedelta(days=1))

    plan = kitchen.start(first, 2)

    assert [portion["mealId"] for portion in _dinner(plan, first)["fromFreezer"]] == [only]
    assert _dinner(plan, first + timedelta(days=1)) is None


def test_a_new_draft_can_use_the_boxes_the_old_one_had(client, household, stocked):
    _, headers = household
    kitchen, (older, _), days, plan = stocked

    again = kitchen.start(days[0], 3)

    assert [portion["mealId"] for portion in _dinner(again, days[1])["fromFreezer"]] == [older]
    assert again["id"] != plan["id"]


def test_discarding_the_draft_frees_the_boxes(client, household, stocked):
    _, headers = household
    _, (older, _), _, plan = stocked

    resp = request(client, "DELETE", f"/api/v1/plans/{plan['id']}", headers=headers)

    assert resp.status_code == 204, resp.text
    assert set(_planned_for(client, headers).values()) == {None}


# ───────── Reserved boxes ─────────


def test_a_reserved_box_cant_be_changed_or_removed_and_an_event_cant_take_it(client, household, stocked):
    _, headers = household
    kitchen, (older, newer), days, _ = stocked
    body = {"recipeId": kitchen.recipes["Lasagne"], "servings": 5}

    put = request(client, "PUT", f"{MEALS}/{older}", headers=headers, json=body)
    delete = request(client, "DELETE", f"{MEALS}/{older}", headers=headers)
    take = request(
        client,
        "POST",
        EVENTS,
        headers=headers,
        json={
            "date": (days[2] + timedelta(days=2)).isoformat(),
            "kind": "needLeftovers",
            "note": None,
            "source": {"from": "freezer", "mealIds": [older]},
        },
    )

    assert [resp.status_code for resp in (put, delete, take)] == [409, 409, 409]
    assert [resp.json()["code"] for resp in (put, delete, take)] == ["mealReserved"] * 3
    # A free box is as editable as before.
    assert request(client, "PUT", f"{MEALS}/{newer}", headers=headers, json=body).status_code == 200
    assert request(client, "DELETE", f"{MEALS}/{newer}", headers=headers).status_code == 204


def test_a_box_an_event_reserved_cant_be_changed_or_removed_either(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers)
    lasagne = kitchen.recipe("Lasagne", freezable=True)
    box = _box(client, headers, lasagne, 4)
    resp = request(
        client,
        "POST",
        EVENTS,
        headers=headers,
        json={
            "date": (today + timedelta(days=3)).isoformat(),
            "kind": "needLeftovers",
            "note": None,
            "source": {"from": "freezer", "mealIds": [box]},
        },
    )
    assert resp.status_code == 201, resp.text

    put = request(client, "PUT", f"{MEALS}/{box}", headers=headers, json={"recipeId": lasagne, "servings": 5})
    delete = request(client, "DELETE", f"{MEALS}/{box}", headers=headers)

    assert [put.status_code, delete.status_code] == [409, 409]
    assert [put.json()["code"], delete.json()["code"]] == ["mealReserved", "mealReserved"]


def test_a_recipe_with_a_reserved_box_cant_be_deleted(client, household, stocked):
    _, headers = household
    kitchen, _, _, _ = stocked

    resp = request(client, "DELETE", f"/api/v1/recipes/{kitchen.recipes['Lasagne']}", headers=headers)

    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "inUse"


# ───────── Editing the day ─────────


def test_a_re_roll_gives_the_day_a_recipe_when_one_passes_and_frees_the_boxes(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers)
    lasagne = kitchen.recipe("Lasagne", freezable=True, minutes=60)
    omelett = kitchen.recipe("Omelett", minutes=20)
    box = _box(client, headers, lasagne, 4)
    day = today + timedelta(days=1)
    _weekday_limit(client, headers, day, 10)
    plan = kitchen.start(day, 1)
    assert _dinner(plan, day)["fromFreezer"][0]["mealId"] == box
    # The limit goes, so recipes pass; the day keeps its box until it is re-rolled.
    _weekday_limit(client, headers, day, None)
    assert _dinner(_current(client, headers), day)["fromFreezer"][0]["mealId"] == box

    resp = _reroll(client, headers, plan, day)

    assert resp.status_code == 200, resp.text
    dinner = _dinner(resp.json(), day)
    assert dinner["fromFreezer"] == []
    assert dinner["recipeId"] in (lasagne, omelett)
    assert _planned_for(client, headers)[box] is None


def test_a_re_roll_with_no_passing_recipe_gives_other_boxes_never_the_same_and_else_keeps_the_day(
    client, household, today
):
    _, headers = household
    kitchen = Kitchen(client, headers)
    lasagne = kitchen.recipe("Lasagne", freezable=True, minutes=60)
    soup = kitchen.recipe("Soppa", freezable=True, minutes=60)
    lasagne_box = _box(client, headers, lasagne, 4)
    day = today + timedelta(days=1)
    _limit(client, headers, day)
    plan = kitchen.start(day, 1)
    assert [p["mealId"] for p in _dinner(plan, day)["fromFreezer"]] == [lasagne_box]

    # No other boxes: 409 and the day keeps its box.
    refused = _reroll(client, headers, plan, day)
    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == "noPassingRecipe"
    assert [p["mealId"] for p in _dinner(_current(client, headers), day)["fromFreezer"]] == [lasagne_box]

    soup_box = _box(client, headers, soup, 4)
    resp = _reroll(client, headers, plan, day)

    assert resp.status_code == 200, resp.text
    assert [p["mealId"] for p in _dinner(resp.json(), day)["fromFreezer"]] == [soup_box]
    assert _planned_for(client, headers) == {lasagne_box: None, soup_box: day.isoformat()}


def test_a_re_roll_of_an_ordinary_day_never_uses_the_freezer(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers)
    kitchen.recipe("Lasagne", freezable=True, minutes=20)
    soup = kitchen.recipe("Soppa", freezable=True, minutes=60)
    _box(client, headers, soup, 4)
    day = today + timedelta(days=1)
    plan = kitchen.start(day, 1)

    resp = _reroll(client, headers, plan, day)

    assert resp.status_code in (200, 409)
    if resp.status_code == 200:
        assert _dinner(resp.json(), day)["fromFreezer"] == []


def test_placing_a_recipe_on_the_day_cooks_it_even_the_recipe_the_boxes_are_of(client, household, stocked):
    _, headers = household
    kitchen, (older, _), days, plan = stocked

    resp = _put_dinner(client, headers, plan, days[1], kitchen.recipes["Lasagne"])

    assert resp.status_code == 200, resp.text
    dinner = _dinner(resp.json(), days[1])
    assert dinner["fromFreezer"] == []
    assert dinner["recipeId"] == kitchen.recipes["Lasagne"]
    assert _planned_for(client, headers)[older] is None


def test_emptying_the_day_frees_the_boxes(client, household, stocked):
    _, headers = household
    _, (older, _), days, plan = stocked

    resp = _clear(client, headers, plan, days[1])

    assert resp.status_code == 200, resp.text
    assert _dinner(resp.json(), days[1]) is None
    assert _days(resp.json())[days[1].isoformat()]["noSuitableOption"] is None
    assert _planned_for(client, headers)[older] is None


def test_a_swap_cant_move_the_day_but_can_put_a_dinner_on_it(client, household, stocked):
    _, headers = household
    kitchen, (older, _), days, plan = stocked

    refused = _swap(client, headers, plan, days[1], days[2])
    assert refused.status_code == 422, refused.text
    assert _planned_for(client, headers)[older] == days[1].isoformat()

    moved = _swap(client, headers, plan, days[2], days[1])

    assert moved.status_code == 200, moved.text
    assert _dinner(moved.json(), days[1])["fromFreezer"] == []
    assert _dinner(moved.json(), days[1])["recipeId"] == kitchen.recipes["Lasagne"]
    assert _dinner(moved.json(), days[2]) is None
    assert _planned_for(client, headers)[older] is None


def test_removing_the_limited_time_event_keeps_the_boxes(client, household, stocked):
    _, headers = household
    _, (older, _), days, _ = stocked
    events = request(
        client,
        "GET",
        EVENTS,
        headers=headers,
        params={"from": days[0].isoformat(), "to": days[2].isoformat()},
    ).json()

    resp = request(client, "DELETE", f"{EVENTS}/{events[0]['id']}", headers=headers)

    assert resp.status_code == 200, resp.text
    draft = _current(client, headers)
    # They fit the day without the limit too, although a recipe would do now (#373).
    assert [meal["mealId"] for meal in _dinner(draft, days[1])["fromFreezer"]] == [older]
    assert _planned_for(client, headers)[older] == days[1].isoformat()


def test_an_event_on_the_day_may_choose_the_boxes_the_planner_gave_it(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers)
    lasagne = kitchen.recipe("Lasagne", freezable=True, minutes=60)
    held = _box(client, headers, lasagne, 4)
    day = today + timedelta(days=1)
    _weekday_limit(client, headers, day, 10)
    plan = kitchen.start(day, 1)
    assert [p["mealId"] for p in _dinner(plan, day)["fromFreezer"]] == [held]
    body = {"kind": "needLeftovers", "note": None, "source": {"from": "freezer", "mealIds": [held]}}

    elsewhere = request(
        client, "POST", EVENTS, headers=headers, json=body | {"date": (day + timedelta(days=2)).isoformat()}
    )
    own = request(client, "POST", EVENTS, headers=headers, json=body | {"date": day.isoformat()})

    assert elsewhere.status_code == 409 and elsewhere.json()["code"] == "mealReserved", elsewhere.text
    assert own.status_code == 201, own.text
    assert [p["mealId"] for p in _dinner(_current(client, headers), day)["fromFreezer"]] == [held]
    assert _planned_for(client, headers) == {held: day.isoformat()}


def _days_pass(org_id: str, plan_id: str, count: int) -> None:
    """Move the plan's days back, as if `count` days had passed: in one transaction and under the lock that every plan
    change takes, so the stash worker, which confirming the plan wakes, never reads it half moved."""

    async def run() -> None:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            async with connection.transaction():
                await connection.execute("SELECT 1 FROM households WHERE id = $1 FOR NO KEY UPDATE", org_id)
                for table in ("plan_days", "plan_day_freezer_meals"):
                    await connection.execute(
                        f"UPDATE {table} SET day = day - $2::int WHERE plan_id = $1", uuid.UUID(plan_id), count
                    )
                await connection.execute(
                    "UPDATE plans SET first_day = first_day - $2::int, last_day = last_day - $2::int WHERE id = $1",
                    uuid.UUID(plan_id),
                    count,
                )
        finally:
            await connection.close()

    asyncio.run(run())


def test_a_past_day_cant_be_edited_and_keeps_its_boxes(client, household, stocked):
    org_id, headers = household
    _, (older, newer), days, plan = stocked
    confirmed = request(client, "POST", f"/api/v1/plans/{plan['id']}/confirm", headers=headers)
    assert confirmed.status_code == 200, confirmed.text
    _days_pass(org_id, plan["id"], 5)
    past = days[1] - timedelta(days=5)
    # The stash worker eats what has passed (#20), at any moment from here on. Its pass runs here too, so that the
    # checks below always see the day eaten.
    _settle(org_id)

    results = [_reroll(client, headers, plan, past), _clear(client, headers, plan, past)]
    placed = _put_dinner(client, headers, plan, past, plan["days"][0]["dinner"]["recipeId"])

    assert [resp.status_code for resp in (*results, placed)] == [422, 422, 422]
    # The day still shows the box it ate, which is out of the freezer: not listed, and not there to remove.
    listed = request(
        client, "GET", "/api/v1/plans/days", headers=headers, params={"from": past.isoformat(), "to": past.isoformat()}
    )
    assert listed.status_code == 200, listed.text
    [shown] = listed.json()
    assert [portion["mealId"] for portion in shown["dinner"]["fromFreezer"]] == [older]
    assert _planned_for(client, headers) == {newer: None}
    assert request(client, "DELETE", f"{MEALS}/{older}", headers=headers).status_code == 404


def test_a_freezer_event_on_the_day_replaces_what_the_planner_made(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers)
    lasagne = kitchen.recipe("Lasagne", freezable=True, minutes=60)
    held = _box(client, headers, lasagne, 4)
    other = _box(client, headers, lasagne, 2)
    day = today + timedelta(days=1)
    _weekday_limit(client, headers, day, 10)
    plan = kitchen.start(day, 1)
    assert [p["mealId"] for p in _dinner(plan, day)["fromFreezer"]] == [held]
    # The day has no event, so it can get one. The event takes the other box; the day lets go of the one it held.
    resp = request(
        client,
        "POST",
        EVENTS,
        headers=headers,
        json={
            "date": day.isoformat(),
            "kind": "needLeftovers",
            "note": None,
            "source": {"from": "freezer", "mealIds": [other]},
        },
    )
    assert resp.status_code == 201, resp.text

    draft = _current(client, headers)

    assert [p["mealId"] for p in _dinner(draft, day)["fromFreezer"]] == [other]
    assert _planned_for(client, headers) == {held: None, other: day.isoformat()}


# ───────── A plan merge ─────────


def test_a_merge_that_replaces_the_day_frees_its_boxes_and_a_draft_day_keeps_its_own(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers)
    lasagne = kitchen.recipe("Lasagne", freezable=True, minutes=60)
    first_box = _box(client, headers, lasagne, 4)
    second_box = _box(client, headers, lasagne, 4)
    first = today + timedelta(days=1)
    day = first + timedelta(days=1)
    _limit(client, headers, day)
    active = kitchen.start(first, 3)
    assert [p["mealId"] for p in _dinner(active, day)["fromFreezer"]] == [first_box]
    confirmed = request(client, "POST", f"/api/v1/plans/{active['id']}/confirm", headers=headers)
    assert confirmed.status_code == 200, confirmed.text

    # A draft over the same days: its day eats the other box, since the active plan's day still reserves its own.
    draft = kitchen.start(first, 3)
    assert [p["mealId"] for p in _dinner(draft, day)["fromFreezer"]] == [second_box]
    merged = request(client, "POST", f"/api/v1/plans/{draft['id']}/confirm", headers=headers)

    assert merged.status_code == 200, merged.text
    assert [p["mealId"] for p in _dinner(merged.json(), day)["fromFreezer"]] == [second_box]
    # The merged day is in the active plan, which has deducted its box (#20): out of the list, not free.
    assert _planned_for(client, headers) == {first_box: None}


def test_a_merge_that_deletes_the_days_after_the_draft_frees_their_boxes(client, household, today):
    _, headers = household
    kitchen = Kitchen(client, headers)
    lasagne = kitchen.recipe("Lasagne", freezable=True, minutes=60)
    box = _box(client, headers, lasagne, 4)
    first = today + timedelta(days=1)
    late = first + timedelta(days=3)
    _limit(client, headers, late)
    active = kitchen.start(first, 5)
    assert _dinner(active, late)["fromFreezer"][0]["mealId"] == box
    request(client, "POST", f"/api/v1/plans/{active['id']}/confirm", headers=headers)
    draft = request(
        client,
        "POST",
        "/api/v1/plans",
        headers=headers,
        json={
            "firstDay": first.isoformat(),
            "lastDay": (first + timedelta(days=1)).isoformat(),
            "keepLaterDinners": False,
        },
    )
    assert draft.status_code == 201, draft.text

    merged = request(client, "POST", f"/api/v1/plans/{draft.json()['id']}/confirm", headers=headers)

    assert merged.status_code == 200, merged.text
    assert _planned_for(client, headers)[box] is None


# ───────── Races ─────────


def _own(method: str, path: str, headers, json=None) -> httpx.Response:
    with httpx.Client(base_url=base_url(), timeout=60.0) as own:
        return request(own, method, path, headers=headers, json=json)


async def _holding(sql: str, *args, work, waiting: int = 1):
    """Run `work(pool)` while a test connection holds the lock `sql` takes; the requests it starts must wait."""
    connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
    try:
        transaction = connection.transaction()
        await transaction.start()
        await connection.execute(sql, *args)
        with ThreadPoolExecutor(max_workers=4) as pool:
            pending = work(pool)
            await _waiting_on_a_lock(connection, count=waiting)
            assert not any(item.done() for item in pending)
            await transaction.rollback()
            return list(await asyncio.gather(*pending))
    finally:
        await connection.close()


def test_planning_takes_the_plans_lock_before_the_boxes(client, household, today):
    org_id, headers = household
    kitchen = Kitchen(client, headers)
    lasagne = kitchen.recipe("Lasagne", freezable=True, minutes=60)
    box = _box(client, headers, lasagne, 4)
    day = today + timedelta(days=1)
    _limit(client, headers, day)
    body = {"firstDay": day.isoformat(), "lastDay": day.isoformat()}

    async def run():
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute("SELECT 1 FROM households WHERE id = $1 FOR NO KEY UPDATE", org_id)
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = asyncio.wrap_future(pool.submit(_own, "POST", "/api/v1/plans", headers, body))
                await _waiting_on_a_lock(connection)
                assert not pending.done()
                # The box is still untouched: the request waits for the plans before it locks any box.
                await connection.execute("SELECT 1 FROM freezer_meals WHERE id = $1 FOR UPDATE NOWAIT", uuid.UUID(box))
                await transaction.rollback()
                return await pending
        finally:
            await connection.close()

    resp = asyncio.run(run())

    assert resp.status_code == 201, resp.text
    assert [p["mealId"] for p in _dinner(resp.json(), day)["fromFreezer"]] == [box]


def test_a_box_changed_while_a_plan_takes_it_ends_in_409_or_a_day_without_it_never_500(client, household, today):
    org_id, headers = household
    kitchen = Kitchen(client, headers)
    lasagne = kitchen.recipe("Lasagne", freezable=True, minutes=60)
    box = _box(client, headers, lasagne, 4)
    day = today + timedelta(days=1)
    _limit(client, headers, day)
    body = {"firstDay": day.isoformat(), "lastDay": day.isoformat()}

    responses = asyncio.run(
        _holding(
            "SELECT 1 FROM freezer_meals WHERE id = $1 FOR UPDATE",
            uuid.UUID(box),
            waiting=2,
            work=lambda pool: [
                asyncio.wrap_future(pool.submit(_own, "POST", "/api/v1/plans", headers, body)),
                asyncio.wrap_future(pool.submit(_own, "DELETE", f"{MEALS}/{box}", headers)),
            ],
        )
    )

    created, deleted = responses
    assert created.status_code == 201, created.text
    assert deleted.status_code in (204, 409), deleted.text
    taken = [p["mealId"] for p in _dinner(created.json(), day)["fromFreezer"]] if _dinner(created.json(), day) else []
    # Either the box was deleted first and the day has none, or the day took it and the delete was refused.
    assert (deleted.status_code, taken) in ((204, []), (409, [box]))


def test_two_re_rolls_of_the_day_at_once_both_succeed_and_leave_it_cooking(client, household, today):
    org_id, headers = household
    kitchen = Kitchen(client, headers)
    lasagne = kitchen.recipe("Lasagne", freezable=True, minutes=60)
    kitchen.recipe("Omelett", minutes=20)
    box = _box(client, headers, lasagne, 4)
    day = today + timedelta(days=1)
    _weekday_limit(client, headers, day, 10)
    plan = kitchen.start(day, 1)
    _weekday_limit(client, headers, day, None)
    path = f"/api/v1/plans/{plan['id']}/days/{day.isoformat()}/reroll"

    responses = asyncio.run(
        _holding(
            "SELECT 1 FROM households WHERE id = $1 FOR NO KEY UPDATE",
            org_id,
            waiting=2,
            work=lambda pool: [asyncio.wrap_future(pool.submit(_own, "POST", path, headers)) for _ in range(2)],
        )
    )

    assert [resp.status_code for resp in responses] == [200, 200], [resp.text for resp in responses]
    assert _dinner(_current(client, headers), day)["fromFreezer"] == []
    assert _planned_for(client, headers)[box] is None


def test_planning_and_editing_a_day_at_once_leave_a_consistent_plan(client, household, stocked):
    org_id, headers = household
    kitchen, (older, newer), days, plan = stocked
    place = f"/api/v1/plans/{plan['id']}/days/{days[1].isoformat()}/dinner"
    body = {"firstDay": days[0].isoformat(), "lastDay": days[2].isoformat()}

    responses = asyncio.run(
        _holding(
            "SELECT 1 FROM households WHERE id = $1 FOR NO KEY UPDATE",
            org_id,
            waiting=2,
            work=lambda pool: [
                asyncio.wrap_future(pool.submit(_own, "POST", "/api/v1/plans", headers, body)),
                asyncio.wrap_future(pool.submit(_own, "PUT", place, headers, {"recipeId": kitchen.recipes["Lasagne"]})),
            ],
        )
    )

    assert responses[0].status_code == 201, responses[0].text
    assert responses[1].status_code in (200, 404), responses[1].text
    reserved = [meal for meal, day in _planned_for(client, headers).items() if day is not None]
    draft = _current(client, headers)
    held = [p["mealId"] for day in draft["days"] if day["dinner"] for p in day["dinner"]["fromFreezer"]]
    # Every reserved box is on exactly one day of the draft, and no day holds an unreserved one.
    assert sorted(reserved) == sorted(held)
    assert len(set(held)) == len(held)


def test_boxes_of_a_draft_whose_days_have_passed_are_free(client, household, stocked):
    org_id, headers = household
    _, (older, _), days, plan = stocked
    _query("UPDATE plans SET first_day = first_day - 30, last_day = last_day - 30 WHERE id = $1", uuid.UUID(plan["id"]))

    assert _planned_for(client, headers)[older] is None
    resp = request(client, "DELETE", f"{MEALS}/{older}", headers=headers)
    assert resp.status_code == 204, resp.text
