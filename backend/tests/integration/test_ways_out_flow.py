"""
What a plan says the household can change on a day without cooking (#414) end to end, against the database of the local
compose stack: every choice is sent to the endpoint that makes the change. tests/unit/routers/test_ways_out_router.py
does the same on many random plans. Every response is checked against openapi/peach.yaml. Every test uses its own
household. "Today" is the database's date in Swedish time.
"""

import uuid
from datetime import date, timedelta
from itertools import permutations

import httpx
import pytest

from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url
from tests.integration.test_no_cooking_flow import DAYS, RULE, Home
from tests.integration.test_plans_flow import _query


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture
def home(client, local_jwt_secret) -> Home:
    org_id = f"org_it_{uuid.uuid4().hex}"
    token = mint_local_token(local_jwt_secret, "user_it_ways_out", org_id)
    return Home(client, {"Authorization": f"Bearer {token}"})


@pytest.fixture(scope="module")
def today() -> date:
    return _query("SELECT (now() AT TIME ZONE 'Europe/Stockholm')::date")[0][0]


def test_each_replacement_solves_the_side_and_the_others_dont(home, today):
    tomorrow = today + timedelta(days=1)
    varied = ["Coleslaw", "Rostade morötter", "Tomatsallad", "Gurka"]
    home.make("Jerk Pork", always=["Mos"], varied=varied)
    home.leftovers(tomorrow, today)
    home.event(tomorrow)
    plan = home.plan(today, 2)

    def put(day: date, *sides: dict) -> httpx.Response:
        return home.call("PUT", f"/api/v1/plans/{plan['id']}/days/{day.isoformat()}/sides", {"sides": list(sides)})

    mash = home.side("Mos") | {"leftovers": False}
    assert put(today, home.side("Mos"), home.side("Coleslaw")).status_code == 200
    assert put(tomorrow, mash).status_code == 200
    replacements = [
        home.side("Coleslaw") | {"leftovers": True},
        home.side("Tomatsallad") | {"leftovers": False},
        home.side("Gurka") | {"leftovers": False},
    ]
    flag = [{**RULE, "sides": [home.flagged("Mos", 30, *replacements, leftovers=True)]}]

    assert home.day(tomorrow)["brokenRules"] == flag
    for solved in (*replacements, mash | {"leftovers": True}):
        assert put(tomorrow, solved).status_code == 200
        assert home.day(tomorrow)["brokenRules"] == []
        assert put(tomorrow, mash).status_code == 200
        assert home.day(tomorrow)["brokenRules"] == flag
    # The carrots are accepted, but they need cooking too.
    assert put(tomorrow, home.side("Rostade morötter")).status_code == 200
    [rule] = home.day(tomorrow)["brokenRules"]
    assert rule["sides"] == [home.flagged("Rostade morötter", 25, *replacements)]


def test_a_swap_is_accepted_exactly_when_the_day_lists_the_other(home, today):
    days = [today + timedelta(days=offset) for offset in range(6)]
    home.make("Gryta", leftoverFriendly=False)
    home.make("Toast", "Bröd", minutes=0, varied=["Rostade morötter", "Tomatsallad"], leftoverFriendly=False)
    home.make("Skål", "Tomat", minutes=0, always=["Tomatsallad"], leftoverFriendly=False)
    home.make("Smörgås", "Bröd", minutes=0, always=["Mos"], leftoverFriendly=False)
    home.event(days[1])
    home.event(days[4], "noDinner")
    plan = home.plan(today, 6)
    for day, name in zip(days, ("Gryta", "Skål", "Toast", "Smörgås"), strict=False):
        assert home.place(plan, day, name).status_code == 200
    path = f"/api/v1/plans/{plan['id']}/days/{days[5].isoformat()}/dinner"
    assert home.call("DELETE", path).status_code == 200

    listed = {day: home.day(day)["swapDates"] for day in days}
    iso = [day.isoformat() for day in days]
    assert listed == {
        days[0]: [iso[2], iso[3], iso[5]],
        days[1]: [iso[2], iso[5]],
        days[2]: [iso[0], iso[1], iso[3], iso[5]],
        days[3]: [iso[0], iso[2], iso[5]],
        days[4]: [],
        days[5]: [],
    }
    answers = []
    # An accepted swap changes the plan, so each pair is checked against the plan as it is then.
    for first, second in permutations(days, 2):
        accepts = second.isoformat() in home.day(first)["swapDates"]
        body = {"from": first.isoformat(), "to": second.isoformat()}
        resp = home.call("POST", f"/api/v1/plans/{plan['id']}/swap", body)
        assert resp.status_code == (200 if accepts else 422), (body, resp.text)
        answers.append(accepts)
        if accepts:
            assert resp.json()["days"] == home._send("GET", "/api/v1/plans/current", None, 200)["active"]["days"]
    assert len(set(answers)) == 2


def test_every_answer_with_the_plan_says_the_same(home, today):
    tomorrow = today + timedelta(days=1)
    home.make("Skål", "Tomat", minutes=0, always=["Mos"], varied=["Tomatsallad"], leftoverFriendly=False)
    path = f"{DAYS}/{today.isoformat()}/dinner"
    home._send("PUT", path, {"recipeId": home.recipes["Skål"]}, 200)
    home.event(today)
    listing = f"{DAYS}?from={today.isoformat()}&to={tomorrow.isoformat()}"
    [added] = home._send("GET", listing, None, 200)
    # A hand-added day is in no plan, so neither endpoint can change it.
    assert added["swapDates"] == []
    assert added["brokenRules"] == [{**RULE, "sides": [home.flagged("Mos", 30)]}]

    period = {"firstDay": today.isoformat(), "lastDay": tomorrow.isoformat()}
    draft = home._send("POST", "/api/v1/plans", period, 201)

    # The day keeps the dinner. Its mash can't be swapped for the salad that is there already.
    assert draft["days"][0]["brokenRules"] == [{**RULE, "sides": [home.flagged("Mos", 30)]}]
    # Tomorrow's own mash would need cooking today, so the two can't swap.
    assert [day["swapDates"] for day in draft["days"]] == [[], []]
    sides = f"/api/v1/plans/{draft['id']}/days/{today.isoformat()}/sides"
    changed = home._send("PUT", sides, {"sides": [home.side("Mos")]}, 200)
    salad = home.side("Tomatsallad") | {"leftovers": False}
    assert changed["days"][0]["brokenRules"] == [{**RULE, "sides": [home.flagged("Mos", 30, salad)]}]
    assert home._send("GET", "/api/v1/plans/current", None, 200)["draft"]["days"] == changed["days"]
    confirmed = home._send("POST", f"/api/v1/plans/{draft['id']}/confirm", None, 200)
    assert confirmed["days"] == changed["days"]
    assert home._send("GET", listing, None, 200) == changed["days"]
