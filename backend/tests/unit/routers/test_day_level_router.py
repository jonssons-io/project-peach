"""The day-level operations (#135) through the router, with real auth and mocked repositories: the range and the past
are checked before anything is read or written, a date inside the active plan's span goes to the plan, and any other
date to the household's hand-added days. Today is 14 December 2026."""

import uuid
from datetime import date

import pytest

from app.repositories.protocols import PlanDayFields, PlanDinnerFields, StoredPlan
from tests.unit.routers.test_plans_router import (
    PORK_ID,
    TACOS_ID,
    _lockable,
    _recipes,
    plan,
)

DAYS = "/api/v1/plans/days"
TODAY = date(2026, 12, 14)
HAND_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")


@pytest.fixture
def kitchen(mock_recipe_repository, mock_ingredient_repository):
    _lockable(mock_recipe_repository, mock_ingredient_repository)
    _recipes(mock_recipe_repository)

    async def _get(household_id, recipe_id):
        return next((r for r in mock_recipe_repository.list_for_household.return_value if r.id == recipe_id), None)

    mock_recipe_repository.get.side_effect = _get


def _hand(*days: PlanDayFields) -> StoredPlan:
    return StoredPlan(
        id=HAND_ID, status="hand", first_day=min(d.day for d in days), last_day=max(d.day for d in days), days=days
    )


@pytest.mark.parametrize(
    ("first", "last"), [("2026-12-20", "2026-12-19"), ("2026-12-14", "2027-03-24")], ids=["reversed", "101 days"]
)
def test_list_days_422_for_a_reversed_or_too_long_range(client, mock_plan_repository, local_auth_header, first, last):
    resp = client.get(DAYS, params={"from": first, "to": last}, headers=local_auth_header)

    assert resp.status_code == 422, resp.text
    mock_plan_repository.planned_days_between.assert_not_awaited()


def test_list_days_of_100_days_is_allowed_and_empty_when_nothing_is_planned(
    client, mock_plan_repository, local_auth_header, local_org_id
):
    resp = client.get(DAYS, params={"from": "2026-12-14", "to": "2027-03-23"}, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    assert resp.json() == []
    mock_plan_repository.planned_days_between.assert_awaited_once_with(
        local_org_id, date(2026, 12, 14), date(2027, 3, 23)
    )


def test_a_past_day_is_422_for_put_and_delete_and_nothing_is_written(
    client, mock_plan_repository, local_auth_header, kitchen
):
    path = f"{DAYS}/2026-12-13/dinner"

    assert client.put(path, json={"recipeId": str(PORK_ID)}, headers=local_auth_header).status_code == 422
    assert client.delete(path, headers=local_auth_header).status_code == 422
    mock_plan_repository.save_hand_day.assert_not_awaited()
    mock_plan_repository.save_days.assert_not_awaited()
    mock_plan_repository.delete_hand_day.assert_not_awaited()


def test_put_outside_the_plan_saves_a_hand_added_day_with_no_extra_and_wakes_the_calendar(
    client, mock_plan_repository, local_auth_header, local_org_id, kitchen, calendar_sync
):
    day = date(2027, 7, 25)
    mock_plan_repository.find_current.return_value = None

    resp = client.put(f"{DAYS}/2027-07-25/dinner", json={"recipeId": str(PORK_ID)}, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    saved = mock_plan_repository.save_hand_day.await_args
    assert saved.args[0] == local_org_id
    placed = saved.args[1]
    assert (placed.day, placed.dinner.recipe_id, placed.dinner.extra_freezer_servings) == (day, PORK_ID, None)
    mock_plan_repository.save_days.assert_not_awaited()
    calendar_sync.wake.assert_called_with(local_org_id)
    assert resp.json()["date"] == "2027-07-25"


def test_put_inside_the_active_plans_span_goes_to_the_plan(
    client, mock_plan_repository, local_auth_header, local_org_id, kitchen
):
    active = plan(
        status="active",
        first_day=TODAY,
        last_day=date(2026, 12, 16),
        days=tuple(PlanDayFields(day=date(2026, 12, d), dinner=None) for d in (14, 15, 16)),
    )
    mock_plan_repository.find_current.side_effect = lambda household_id, status, today: (
        active if status == "active" else None
    )
    mock_plan_repository.get.return_value = active

    resp = client.put(f"{DAYS}/2026-12-15/dinner", json={"recipeId": str(TACOS_ID)}, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    mock_plan_repository.save_hand_day.assert_not_awaited()
    assert mock_plan_repository.save_days.await_args.args[1] == active.id


def test_delete_of_a_hand_added_day_deletes_it_and_a_date_with_nothing_changes_nothing(
    client, mock_plan_repository, local_auth_header, local_org_id, calendar_sync
):
    day = PlanDayFields(
        day=date(2027, 7, 25), dinner=PlanDinnerFields(recipe_id=PORK_ID, recipe_name="Fläskfilé", servings=4)
    )
    mock_plan_repository.get_hand.return_value = _hand(day)
    mock_plan_repository.delete_hand_day.return_value = True

    resp = client.delete(f"{DAYS}/2027-07-25/dinner", headers=local_auth_header)

    assert resp.status_code == 200
    mock_plan_repository.delete_hand_day.assert_awaited_once_with(local_org_id, date(2027, 7, 25))
    calendar_sync.wake.assert_called_with(local_org_id)

    calendar_sync.wake.reset_mock()
    mock_plan_repository.delete_hand_day.return_value = False
    assert client.delete(f"{DAYS}/2027-07-26/dinner", headers=local_auth_header).status_code == 200
    calendar_sync.wake.assert_not_called()


def test_the_hand_added_plan_is_no_plan_by_id(client, mock_plan_repository, local_auth_header):
    # `get` never returns it, so no plan-id operation reaches its days.
    mock_plan_repository.get.return_value = None

    resp = client.put(
        f"/api/v1/plans/{HAND_ID}/days/2027-07-25/dinner", json={"recipeId": str(PORK_ID)}, headers=local_auth_header
    )

    assert resp.status_code == 404
