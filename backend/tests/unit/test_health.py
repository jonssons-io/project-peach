"""GET /health: open, and independent of the database."""


def test_health_needs_no_sign_in(client, mock_status_repository):
    resp = client.get("/health")

    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/json"
    assert resp.json() == {"status": "ok"}
    mock_status_repository.get_value.assert_not_called()
