"""GET /api/v1/calendars is a stub until #82's implementation: 501 Problem JSON with a token. TODO(#82)."""


def test_list_calendars_is_not_implemented_yet(client, local_auth_header):
    resp = client.get("/api/v1/calendars", headers=local_auth_header)

    assert resp.status_code == 501
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json() == {"status": 501, "title": "Not Implemented", "detail": "Not implemented yet."}
