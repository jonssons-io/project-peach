"""The live shopping WebSocket's contract stubs (#237). TODO(#237): replace with the real tests."""

import pytest
from starlette.testclient import WebSocketDenialResponse


def test_plain_get_needs_a_token(client):
    assert client.get("/api/v1/shopping-lists/live").status_code == 401


def test_plain_get_with_a_token_is_a_stub(client, local_auth_header):
    resp = client.get("/api/v1/shopping-lists/live", headers=local_auth_header)

    assert resp.status_code == 501
    assert resp.headers["content-type"] == "application/problem+json"


def test_upgrade_is_refused_with_problem_json(client):
    with pytest.raises(WebSocketDenialResponse) as refused, client.websocket_connect("/api/v1/shopping-lists/live"):
        pass

    assert refused.value.status_code == 501
    assert refused.value.headers["content-type"] == "application/problem+json"
