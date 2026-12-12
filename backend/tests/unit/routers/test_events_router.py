"""The event endpoints are stubs until #60's implementation: 501 Problem JSON with a token. TODO(#60)."""

import pytest

EVENT_ID = "3c9e2a7d-5b1f-4d8e-a2c6-9f0b7e1d4a58"


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/v1/events?from=2026-12-14&to=2026-12-27"),
        ("POST", "/api/v1/events"),
        ("PUT", f"/api/v1/events/{EVENT_ID}"),
        ("DELETE", f"/api/v1/events/{EVENT_ID}"),
    ],
)
def test_event_operations_are_not_implemented_yet(client, local_auth_header, method, path):
    resp = client.request(method, path, headers=local_auth_header)

    assert resp.status_code == 501
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json() == {"status": 501, "title": "Not Implemented", "detail": "Not implemented yet."}
