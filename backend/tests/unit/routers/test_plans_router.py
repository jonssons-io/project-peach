"""The plan endpoints are stubs until #58's implementation: 501 Problem JSON with a token. TODO(#58)."""

import pytest

PLAN_ID = "7b1e4c2a-9d3f-4a8b-b6e5-2c1d0f9a8e7b"


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/api/v1/plans"),
        ("GET", "/api/v1/plans/current"),
        ("DELETE", f"/api/v1/plans/{PLAN_ID}"),
        ("POST", f"/api/v1/plans/{PLAN_ID}/confirm"),
    ],
)
def test_plan_operations_are_not_implemented_yet(client, local_auth_header, method, path):
    resp = client.request(method, path, headers=local_auth_header)

    assert resp.status_code == 501
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json() == {"status": 501, "title": "Not Implemented", "detail": "Not implemented yet."}
