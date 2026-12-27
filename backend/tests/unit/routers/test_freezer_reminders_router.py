"""The freezer reminder preference through the router, with real auth and a mocked repository."""

import pytest


def test_a_user_who_never_saved_it_gets_enabled_true(client, mock_freezer_reminder_repository, local_auth_header):
    resp = client.get("/api/v1/push/freezer-reminders", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == {"enabled": True}
    mock_freezer_reminder_repository.get_preference.assert_awaited_once_with("user_test_123")
    mock_freezer_reminder_repository.save_preference.assert_not_awaited()


@pytest.mark.parametrize("saved", [True, False])
def test_the_saved_preference_is_returned(client, mock_freezer_reminder_repository, local_auth_header, saved):
    mock_freezer_reminder_repository.get_preference.return_value = saved

    resp = client.get("/api/v1/push/freezer-reminders", headers=local_auth_header)

    assert resp.json() == {"enabled": saved}


@pytest.mark.parametrize("enabled", [True, False])
def test_put_saves_it_for_the_user_and_returns_it(client, mock_freezer_reminder_repository, local_auth_header, enabled):
    resp = client.put("/api/v1/push/freezer-reminders", json={"enabled": enabled}, headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == {"enabled": enabled}
    mock_freezer_reminder_repository.save_preference.assert_awaited_once_with("user_test_123", enabled)


@pytest.mark.parametrize("body", [{}, {"enabled": "yes"}, {"enabled": 1}, {"enabled": None}, []])
def test_put_with_a_body_that_is_not_a_boolean_is_422_problem_json(
    client, mock_freezer_reminder_repository, local_auth_header, body
):
    resp = client.put("/api/v1/push/freezer-reminders", json=body, headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.headers["content-type"] == "application/problem+json"
    mock_freezer_reminder_repository.save_preference.assert_not_awaited()


def test_both_operations_need_an_active_household(client, local_auth_header_without_org):
    assert client.get("/api/v1/push/freezer-reminders", headers=local_auth_header_without_org).status_code == 403
    put = client.put("/api/v1/push/freezer-reminders", json={"enabled": False}, headers=local_auth_header_without_org)
    assert put.status_code == 403


def test_it_is_not_the_thaw_reminder_preference(
    client, mock_freezer_reminder_repository, mock_thaw_reminder_repository, local_auth_header
):
    client.put("/api/v1/push/freezer-reminders", json={"enabled": False}, headers=local_auth_header)

    mock_freezer_reminder_repository.save_preference.assert_awaited_once_with("user_test_123", False)
    mock_thaw_reminder_repository.save_preference.assert_not_awaited()
