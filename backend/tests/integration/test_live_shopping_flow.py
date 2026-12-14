"""
Live shopping updates end to end (#237), against the local compose stack: the WebSocket tells a household's open apps
that its shopping lists changed, after the change is saved, and only that household. Every REST response is checked
against openapi/peach.yaml; the WebSocket itself is described in the operation `openLiveShopping`.
"""

# ruff: noqa: F811 (the imported fixtures are used by name)
from __future__ import annotations

import json
import time
import uuid
from contextlib import ExitStack

import pytest
from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.sync.client import ClientConnection, connect

from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request
from tests.integration.test_extra_items_flow import _add, _remove
from tests.integration.test_freezer_planning_flow import client, household, today  # noqa: F401 (fixtures)
from tests.integration.test_shopping_lists_flow import (  # noqa: F401 (fixtures)
    LISTS,
    _at_home,
    _lists,
    _settle,
    _status,
    kitchen,
)

LIVE = f"{LISTS}/live"
CHANGED = {"type": "shoppingListsChanged"}


def _url() -> str:
    return base_url().replace("http://", "ws://").replace("https://", "wss://") + LIVE


def _token(headers: dict[str, str]) -> str:
    return headers["Authorization"].removeprefix("Bearer ")


def _open(token: str) -> ClientConnection:
    return connect(_url(), subprotocols=["peach.v1", f"bearer.{token}"], open_timeout=10)


def _message(ws: ClientConnection, timeout: float = 5) -> dict | None:
    """The next message, or None when nothing arrives in time (a heartbeat is skipped)."""
    deadline = time.monotonic() + timeout
    while (left := deadline - time.monotonic()) > 0:
        try:
            message = json.loads(ws.recv(timeout=left))
        except TimeoutError:
            return None
        if message != {"type": "heartbeat"}:
            return message
    return None


def _refused(token: str | None) -> InvalidStatus:
    subprotocols = ["peach.v1"] + ([] if token is None else [f"bearer.{token}"])
    with pytest.raises(InvalidStatus) as refused:
        connect(_url(), subprotocols=subprotocols, open_timeout=10)
    return refused.value


# ───────── Signing in, before the upgrade ─────────


def test_an_upgrade_needs_a_valid_token_and_a_household(client, household, local_jwt_secret):
    _, headers = household

    no_token = _refused(None).response
    bad_token = _refused("not.a.token").response
    no_household = _refused(mint_local_token(local_jwt_secret, "user_it_live", None)).response

    assert no_token.status_code == bad_token.status_code == 401
    assert no_token.headers["content-type"] == "application/problem+json"
    assert json.loads(no_token.body)["status"] == 401
    assert no_household.status_code == 403
    assert json.loads(no_household.body)["status"] == 403
    # A real token still works afterwards.
    with _open(_token(headers)) as ws:
        assert ws.subprotocol == "peach.v1"


def test_a_plain_request_is_426_and_needs_a_token(client, household):
    _, headers = household

    assert client.get(LIVE).status_code == 401
    resp = request(client, "GET", LIVE, headers=headers)

    assert resp.status_code == 426
    assert resp.headers["upgrade"] == "websocket"


# ───────── What a change sends, and to whom ─────────


def test_a_change_made_by_request_reaches_the_households_other_phones_but_not_another_household(
    client, household, kitchen, today, local_jwt_secret
):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta"})
    _settle(org_id)
    big = _lists(client, headers)[0]
    stranger = mint_local_token(local_jwt_secret, "user_it_stranger", f"org_it_{uuid.uuid4().hex}")

    with _open(_token(headers)) as this_phone, _open(_token(headers)) as other_phone, _open(stranger) as elsewhere:
        resp = _status(client, headers, big, "Lök", "inBasket")
        assert resp.status_code == 200

        assert _message(this_phone) == CHANGED
        assert _message(other_phone) == CHANGED
        assert _message(elsewhere, timeout=2) is None
        # The change is saved when the message arrives: the first read after it shows it.
        assert [i["status"] for i in _lists(client, headers)[0]["items"] if i["name"] == "Lök"] == ["inBasket"]


def test_a_request_that_changes_nothing_or_fails_sends_nothing(client, household, kitchen, today):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta"})
    _settle(org_id)
    big = _lists(client, headers)[0]

    with _open(_token(headers)) as ws:
        assert _status(client, headers, big, "Lök", "inBasket").status_code == 200
        assert _message(ws) == CHANGED

        assert _status(client, headers, big, "Lök", "inBasket").status_code == 200  # the same again
        too_much = _at_home(client, headers, big, "Pasta", 10_000)  # refused
        assert too_much.status_code == 422

        assert _message(ws, timeout=2) is None


def test_adding_and_removing_an_extra_item_is_pushed_but_a_replay_is_not(client, household, kitchen, today):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta"})
    _settle(org_id)
    big = _lists(client, headers)[0]
    item_id = str(uuid.uuid4())

    with _open(_token(headers)) as ws:
        added = _add(client, headers, big, "Tvål", id=item_id)
        assert added.status_code == 201
        assert _message(ws) == CHANGED

        assert _add(client, headers, big, "Tvål", id=item_id).status_code == 200  # a replay changes nothing
        assert _message(ws, timeout=2) is None

        assert _remove(client, headers, big, item_id).status_code == 204
        assert _message(ws) == CHANGED


def test_a_rebuild_by_the_backend_itself_is_pushed(client, household, kitchen, today):
    org_id, headers = household
    kitchen.plan(org_id, {0: "Gryta"})
    _settle(org_id)
    recipe = request(client, "GET", f"/api/v1/recipes/{kitchen.recipes['Gryta']}", headers=headers).json()
    for line in recipe["lines"]:
        if line["ingredientId"] == kitchen.ingredients["Pasta"]:
            line["amount"] = 900
    recipe.pop("id")

    with _open(_token(headers)) as ws:
        put = request(client, "PUT", f"/api/v1/recipes/{kitchen.recipes['Gryta']}", headers=headers, json=recipe)
        assert put.status_code == 200, put.text

        # The stash worker rebuilds the lists a moment later, and the push follows its commit.
        assert _message(ws, timeout=30) == CHANGED
        assert [i["amount"] for i in _lists(client, headers)[0]["items"] if i["name"] == "Pasta"] == [900]


# ───────── Limits ─────────


def test_an_eleventh_connection_of_a_user_closes_the_oldest(client, household):
    _, headers = household
    with ExitStack() as stack:
        sockets = [stack.enter_context(_open(_token(headers))) for _ in range(11)]

        with pytest.raises(ConnectionClosed) as closed:
            sockets[0].recv(timeout=5)

        assert closed.value.rcvd is not None
        assert (closed.value.rcvd.code, closed.value.rcvd.reason) == (4008, "tooMany")
        assert sockets[1].protocol.state.name == "OPEN"
        assert sockets[10].protocol.state.name == "OPEN"
