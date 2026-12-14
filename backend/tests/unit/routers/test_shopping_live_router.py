"""The live shopping WebSocket (#237): sign-in before the upgrade, the messages and the connection rules."""

from __future__ import annotations

import pytest
from starlette.testclient import WebSocketDenialResponse
from starlette.websockets import WebSocketDisconnect

from app.live_shopping import LiveLimits, ShoppingEventHub
from app.routers import shopping_live
from app.services.household import Household

URL = "/api/v1/shopping-lists/live"
CHANGED = {"type": "shoppingListsChanged"}
HEARTBEAT = {"type": "heartbeat"}


@pytest.fixture(autouse=True)
def hub(monkeypatch):
    """A fresh hub with short times, and a household lookup that needs no database."""
    fresh = ShoppingEventHub(LiveLimits(heartbeat_seconds=0.2, max_age_seconds=30, send_timeout_seconds=1))
    monkeypatch.setattr(shopping_live, "shopping_hub", fresh)

    async def ensure(organization):
        return Household(id=organization.org_id, user_id=organization.user_id)

    monkeypatch.setattr(shopping_live, "_ensure_household", ensure)
    return fresh


def _connect(client, token, *, protocols=None):
    return client.websocket_connect(URL, subprotocols=protocols or ["peach.v1", f"bearer.{token}"])


def _notify(client, hub, household_id):
    client.portal.call(hub.notify, household_id)


def test_plain_get_needs_a_token(client):
    assert client.get(URL).status_code == 401


def test_plain_get_with_a_token_is_426(client, local_auth_header):
    resp = client.get(URL, headers=local_auth_header)

    assert resp.status_code == 426
    assert resp.headers["upgrade"] == "websocket"
    assert resp.headers["content-type"] == "application/problem+json"


def test_upgrade_without_a_token_is_401_problem_json(client):
    with pytest.raises(WebSocketDenialResponse) as refused, client.websocket_connect(URL, subprotocols=["peach.v1"]):
        pass

    assert refused.value.status_code == 401
    assert refused.value.headers["content-type"] == "application/problem+json"
    assert refused.value.json()["status"] == 401


def test_upgrade_with_a_bad_token_is_401(client):
    with pytest.raises(WebSocketDenialResponse) as refused, _connect(client, "not.a.token"):
        pass

    assert refused.value.status_code == 401


def test_upgrade_without_an_active_household_is_403(client, local_jwt_secret, local_user_id):
    from tests.conftest import mint_local_token

    token = mint_local_token(local_jwt_secret, local_user_id, None)

    with pytest.raises(WebSocketDenialResponse) as refused, _connect(client, token):
        pass

    assert refused.value.status_code == 403
    assert refused.value.headers["content-type"] == "application/problem+json"


def test_a_browser_token_in_the_subprotocol_opens_the_connection(client, local_jwt_token, hub):
    with _connect(client, local_jwt_token) as ws:
        assert ws.accepted_subprotocol == "peach.v1"
        assert hub.count() == 1
    assert hub.count() == 0


def test_the_token_is_never_echoed_as_the_subprotocol(client, local_jwt_token):
    with _connect(client, local_jwt_token) as ws:
        assert local_jwt_token not in (ws.accepted_subprotocol or "")


def test_a_script_may_send_an_authorization_header(client, local_auth_header, hub):
    with client.websocket_connect(URL, headers=local_auth_header) as ws:
        assert ws.accepted_subprotocol is None
        assert ws.receive_json() == HEARTBEAT


def test_an_idle_connection_gets_heartbeats(client, local_jwt_token):
    with _connect(client, local_jwt_token) as ws:
        assert ws.receive_json() == HEARTBEAT
        assert ws.receive_json() == HEARTBEAT


def test_a_change_reaches_every_connection_of_the_household(client, local_jwt_token, local_org_id, hub):
    with _connect(client, local_jwt_token) as first, _connect(client, local_jwt_token) as second:
        _notify(client, hub, local_org_id)

        assert first.receive_json() == CHANGED
        assert second.receive_json() == CHANGED


def test_a_change_of_another_household_is_not_sent(client, local_jwt_token, hub):
    with _connect(client, local_jwt_token) as ws:
        _notify(client, hub, "org_somebody_else")

        assert ws.receive_json() == HEARTBEAT


def test_changes_close_together_give_one_message(client, local_jwt_token, local_org_id, hub):
    with _connect(client, local_jwt_token) as ws:
        # Within one turn of the event loop, as a rebuild that changes many rows would.
        client.portal.call(lambda: [hub.notify(local_org_id) for _ in range(50)])

        assert ws.receive_json() == CHANGED
        assert ws.receive_json() == HEARTBEAT
        _notify(client, hub, local_org_id)
        assert ws.receive_json() == CHANGED


def test_what_the_client_sends_is_ignored(client, local_jwt_token, local_org_id, hub):
    with _connect(client, local_jwt_token) as ws:
        ws.send_text("hello")
        ws.send_json({"type": "shoppingListsChanged"})
        _notify(client, hub, local_org_id)

        assert ws.receive_json() == CHANGED


def test_a_large_client_message_closes_with_1009(client, local_jwt_token):
    with _connect(client, local_jwt_token) as ws:
        ws.send_text("x" * 4096)

        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
            ws.receive_json()
    assert closed.value.code == 1009


def test_a_connection_lives_at_most_max_age(client, local_jwt_token, monkeypatch, hub):
    monkeypatch.setattr(hub, "limits", LiveLimits(heartbeat_seconds=30, max_age_seconds=0.3))

    with _connect(client, local_jwt_token) as ws, pytest.raises(WebSocketDisconnect) as closed:
        ws.receive_json()

    assert closed.value.code == 4000
    assert closed.value.reason == "reconnect"


def test_the_oldest_connection_of_a_user_gives_way_over_the_limit(client, local_jwt_token, monkeypatch, hub):
    monkeypatch.setattr(hub, "limits", LiveLimits(heartbeat_seconds=30, max_per_user=2, max_per_household=50))

    with _connect(client, local_jwt_token) as oldest, _connect(client, local_jwt_token) as middle:
        with _connect(client, local_jwt_token) as newest:
            with pytest.raises(WebSocketDisconnect) as closed:
                oldest.receive_json()
            assert closed.value.code == 4008
            assert closed.value.reason == "tooMany"
            assert hub.count() == 2
            assert middle.accepted_subprotocol == newest.accepted_subprotocol == "peach.v1"


def test_the_oldest_connection_of_a_household_gives_way_over_the_limit(client, local_jwt_token, local_org_id, hub):
    hub.limits = LiveLimits(heartbeat_seconds=30, max_per_user=10, max_per_household=3)
    others = [hub.open(local_org_id, f"user_{n}") for n in range(3)]

    with _connect(client, local_jwt_token):
        assert others[0].close_code == 4008
        assert others[1].close_code is None
        assert hub.count(local_org_id) == 3
