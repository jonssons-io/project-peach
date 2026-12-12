"""GET /health: open, and independent of the database."""


def test_health_needs_no_sign_in(client, mock_status_repository):
    resp = client.get("/health")

    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/json"
    assert resp.json() == {"status": "ok", "version": "local"}
    mock_status_repository.get_value.assert_not_called()


def test_health_reports_the_build(client, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "app_version", "sha-e1fff6159ac7")

    assert client.get("/health").json() == {"status": "ok", "version": "sha-e1fff6159ac7"}
