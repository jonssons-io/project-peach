"""Plan editing through the router (#66), with real auth and mocked repositories: swapping two days, re-rolling a
day, taking a dinner away, and each day's brokenRules. Today is 14 December 2026."""

import uuid
from dataclasses import replace
from datetime import date
from unittest.mock import MagicMock, call

import pytest

from app.repositories.protocols import MainSide, PlanDayFields, PlanDinnerFields, StoredEvent
from app.services.settings import DEFAULT_SETTINGS
from app.weekdays import WEEKDAYS
from tests.unit.routers.test_plans_router import (
    BROCCOLI,
    COLESLAW,
    COLESLAW_ID,
    PLAN_ID,
    PORK_ID,
    SOUP_ID,
    TACOS_ID,
    _lockable,
    _recipes,
    locked,
    plan,
    recipe,
    save_draft,  # noqa: F401 (a fixture)
)

MON, TUE, WED, THU = date(2026, 12, 14), date(2026, 12, 15), date(2026, 12, 16), date(2026, 12, 17)
SWAP_PATH = f"/api/v1/plans/{PLAN_ID}/swap"


def _reroll_path(day: date) -> str:
    return f"/api/v1/plans/{PLAN_ID}/days/{day.isoformat()}/reroll"


def _dinner_path(day: date) -> str:
    return f"/api/v1/plans/{PLAN_ID}/days/{day.isoformat()}/dinner"


def _dinner(recipe_id, name, servings=4, side=None) -> PlanDinnerFields:
    return PlanDinnerFields(
        recipe_id=recipe_id, recipe_name=name, servings=servings, sides=() if side is None else (side,)
    )


def _week():
    """Monday Fläskfilé with broccoli at 6 servings, Tuesday Tacos, Wednesday flagged, Thursday emptied by hand."""
    return plan(
        first_day=MON,
        last_day=THU,
        days=(
            PlanDayFields(day=MON, dinner=_dinner(PORK_ID, "Fläskfilé", 6, side=BROCCOLI)),
            PlanDayFields(day=TUE, dinner=_dinner(TACOS_ID, "Tacos")),
            PlanDayFields(day=WED, dinner=None, no_suitable_option=()),
            PlanDayFields(day=THU, dinner=None, emptied_by_hand=True),
        ),
    )


@pytest.fixture
def week(mock_plan_repository, mock_recipe_repository, mock_ingredient_repository):
    mock_plan_repository.get.return_value = _week()
    mock_plan_repository.cooking_days_around.return_value = [(MON, PORK_ID), (TUE, TACOS_ID)]
    _lockable(mock_recipe_repository, mock_ingredient_repository)
    _recipes(mock_recipe_repository, recipe(SOUP_ID, "Soppa"))

    async def _get(household_id, recipe_id):
        return next((r for r in mock_recipe_repository.list_for_household.return_value if r.id == recipe_id), None)

    mock_recipe_repository.get.side_effect = _get


def _with_sunday():
    """The week from Sunday 13 December, the day before today."""
    week = _week()
    return replace(
        week, first_day=date(2026, 12, 13), days=(PlanDayFields(day=date(2026, 12, 13), dinner=None), *week.days)
    )


def _event(day: date, kind: str, **fields) -> StoredEvent:
    return StoredEvent(id=uuid.uuid4(), day=day, kind=kind, note=None, **fields)


# ───────── swapPlanDays ─────────


@pytest.mark.usefixtures("week")
def test_swap_moves_the_recipes_and_their_sides_and_keeps_each_days_servings(
    client, mock_plan_repository, local_auth_header, local_org_id, calendar_sync
):
    resp = client.post(SWAP_PATH, json={"from": "2026-12-14", "to": "2026-12-15"}, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    mock_plan_repository.save_days.assert_awaited_once_with(
        local_org_id,
        PLAN_ID,
        [
            PlanDayFields(day=MON, dinner=_dinner(TACOS_ID, "Tacos", 6)),
            PlanDayFields(day=TUE, dinner=_dinner(PORK_ID, "Fläskfilé", 4, side=BROCCOLI)),
        ],
    )
    calendar_sync.wake.assert_called_once_with(local_org_id)  # both days' calendar entries change


@pytest.mark.usefixtures("week")
@pytest.mark.parametrize("empty", [WED, THU])
def test_swap_to_an_empty_day_moves_the_dinner_at_that_days_servings_and_empties_its_day_by_hand(
    client,
    mock_plan_repository,
    mock_settings_repository,
    mock_event_repository,
    local_auth_header,
    local_org_id,
    empty,
):
    mock_settings_repository.get.return_value = replace(DEFAULT_SETTINGS, default_servings=3)
    mock_event_repository.list_between.return_value = [_event(empty, "moreServings", servings=8)]

    resp = client.post(SWAP_PATH, json={"from": "2026-12-14", "to": empty.isoformat()}, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    mock_plan_repository.save_days.assert_awaited_once_with(
        local_org_id,
        PLAN_ID,
        [
            PlanDayFields(day=MON, dinner=None, emptied_by_hand=True),
            PlanDayFields(day=empty, dinner=_dinner(PORK_ID, "Fläskfilé", 8, side=BROCCOLI)),
        ],
    )


@pytest.mark.usefixtures("week")
def test_swap_locks_the_plans_then_the_recipes_then_the_sides_then_reads_again_before_writing(
    client, mock_plan_repository, mock_recipe_repository, mock_ingredient_repository, local_auth_header, local_org_id
):
    calls = MagicMock()
    calls.attach_mock(mock_plan_repository.lock_plans, "lock_plans")
    calls.attach_mock(mock_plan_repository.get, "get")
    calls.attach_mock(mock_recipe_repository.get_locked, "get_recipe_locked")
    calls.attach_mock(mock_ingredient_repository.get_locked, "get_ingredient_locked")
    calls.attach_mock(mock_plan_repository.save_days, "save_days")

    resp = client.post(SWAP_PATH, json={"from": "2026-12-14", "to": "2026-12-15"}, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    assert calls.mock_calls[:8] == [
        call.lock_plans(local_org_id),  # the one that reads what was bought first (#80)
        call.lock_plans(local_org_id),
        call.get(local_org_id, PLAN_ID),
        call.get_recipe_locked(local_org_id, PORK_ID, for_change=False),
        call.get_recipe_locked(local_org_id, TACOS_ID, for_change=False),
        call.get_ingredient_locked(local_org_id, BROCCOLI.ingredient_id, for_change=False),
        call.get(local_org_id, PLAN_ID),
        call.save_days(local_org_id, PLAN_ID, mock_plan_repository.save_days.await_args.args[2]),
    ]


@pytest.mark.usefixtures("week")
def test_swap_finds_no_dinner_to_move_once_its_recipe_was_deleted_meanwhile(
    client, mock_plan_repository, local_auth_header
):
    """The recipe delete emptied the day while the swap waited for the recipe's lock."""
    emptied = replace(_week(), days=(PlanDayFields(day=MON, dinner=None), *_week().days[1:]))
    mock_plan_repository.get.side_effect = [_week(), emptied]

    resp = client.post(SWAP_PATH, json={"from": "2026-12-14", "to": "2026-12-15"}, headers=local_auth_header)

    assert resp.status_code == 422, resp.text
    assert "doesn't cook a recipe of its own" in resp.json()["detail"]
    mock_plan_repository.save_days.assert_not_awaited()


@pytest.mark.usefixtures("week")
@pytest.mark.parametrize(
    ("body", "detail"),
    [
        ({"from": "2026-12-14", "to": "2026-12-14"}, "same day"),
        ({"from": "2026-12-14", "to": "2026-12-18"}, "not a day of the plan"),
        ({"from": "2026-12-13", "to": "2026-12-14"}, "not a day of the plan"),
        ({"from": "2026-12-16", "to": "2026-12-14"}, "doesn't cook a recipe of its own"),
        ({"from": "2026-12-17", "to": "2026-12-14"}, "doesn't cook a recipe of its own"),
    ],
)
def test_swap_that_cant_be_made_is_422(client, mock_plan_repository, local_auth_header, body, detail):
    resp = client.post(SWAP_PATH, json=body, headers=local_auth_header)

    assert resp.status_code == 422, resp.text
    assert detail in resp.json()["detail"]
    mock_plan_repository.save_days.assert_not_awaited()


@pytest.mark.usefixtures("week")
def test_swap_with_a_day_before_today_is_422(client, mock_plan_repository, local_auth_header):
    mock_plan_repository.get.return_value = _with_sunday()

    resp = client.post(SWAP_PATH, json={"from": "2026-12-14", "to": "2026-12-13"}, headers=local_auth_header)

    assert resp.status_code == 422, resp.text
    assert "before today" in resp.json()["detail"]


@pytest.mark.usefixtures("week")
@pytest.mark.parametrize(
    "event",
    [
        {"kind": "noDinner"},
        {"kind": "needLeftovers", "source_day": MON},
        {"kind": "needLeftovers", "meal_ids": (uuid.uuid4(),)},
    ],
)
@pytest.mark.parametrize("on_from", [True, False])
def test_swap_with_a_no_dinner_or_leftovers_day_is_422(
    client, mock_plan_repository, mock_event_repository, local_auth_header, event, on_from
):
    mock_event_repository.list_between.return_value = [_event(TUE, **event)]
    body = {"from": "2026-12-15", "to": "2026-12-14"} if on_from else {"from": "2026-12-14", "to": "2026-12-15"}

    resp = client.post(SWAP_PATH, json=body, headers=local_auth_header)

    assert resp.status_code == 422, resp.text
    assert "only through that event" in resp.json()["detail"]
    mock_plan_repository.save_days.assert_not_awaited()


def test_swap_in_an_unknown_plan_is_404(client, local_auth_header):
    resp = client.post(SWAP_PATH, json={"from": "2026-12-14", "to": "2026-12-15"}, headers=local_auth_header)

    assert resp.status_code == 404, resp.text


@pytest.mark.parametrize(
    "body",
    [{"from": "2026-12-14"}, {"from": "2026-12-14", "to": 20261215}, {"from": "14/12/2026", "to": "2026-12-15"}],
)
def test_swap_with_a_malformed_body_is_422(client, mock_plan_repository, local_auth_header, body):
    resp = client.post(SWAP_PATH, json=body, headers=local_auth_header)

    assert resp.status_code == 422, resp.text
    mock_plan_repository.lock_plans.assert_not_awaited()


# ───────── rerollPlanDay ─────────


@pytest.mark.usefixtures("week")
def test_reroll_picks_another_main_that_passes_and_never_the_same_one(
    client, mock_plan_repository, local_auth_header, local_org_id, calendar_sync
):
    resp = client.post(_reroll_path(TUE), headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    [placed] = mock_plan_repository.save_days.await_args.args[2]
    # Fläskfilé is on Monday (the recipe gap), Tacos is the day's own, and Coleslaw is a side: only Soppa is left.
    assert placed == PlanDayFields(day=TUE, dinner=_dinner(SOUP_ID, "Soppa", 4))
    calendar_sync.wake.assert_called_once_with(local_org_id)


@pytest.mark.usefixtures("week")
def test_reroll_fills_an_empty_day(client, mock_plan_repository, local_auth_header):
    resp = client.post(_reroll_path(THU), headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    [placed] = mock_plan_repository.save_days.await_args.args[2]
    # Fläskfilé and Tacos are planned earlier in the week, within the recipe gap.
    assert placed.dinner is not None and placed.dinner.recipe_id == SOUP_ID
    assert placed.emptied_by_hand is False and placed.no_suitable_option is None


@pytest.mark.usefixtures("week")
def test_reroll_is_409_when_no_other_main_passes(
    client, mock_plan_repository, mock_settings_repository, local_auth_header, calendar_sync
):
    limits = dict.fromkeys(WEEKDAYS) | {WEEKDAYS[TUE.weekday()]: 20}
    mock_settings_repository.get.return_value = replace(DEFAULT_SETTINGS, max_cooking_minutes=limits)

    resp = client.post(_reroll_path(TUE), headers=local_auth_header)

    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "noPassingRecipe"
    mock_plan_repository.save_days.assert_not_awaited()
    calendar_sync.wake.assert_not_called()


@pytest.mark.usefixtures("week")
def test_reroll_passes_over_a_recipe_deleted_or_made_a_side_meanwhile(
    client, mock_plan_repository, mock_recipe_repository, local_auth_header
):
    mock_recipe_repository.get_locked.side_effect = lambda household_id, recipe_id, for_change: (
        None if recipe_id == SOUP_ID else locked(recipe_id, is_side=recipe_id == COLESLAW_ID)
    )

    resp = client.post(_reroll_path(TUE), headers=local_auth_header)

    assert resp.status_code == 409, resp.text
    mock_plan_repository.save_days.assert_not_awaited()


@pytest.mark.usefixtures("week")
def test_reroll_locks_the_plans_then_the_recipe_then_the_side(
    client, mock_plan_repository, mock_recipe_repository, local_auth_header, local_org_id
):
    _recipes(mock_recipe_repository, replace(recipe(SOUP_ID, "Soppa"), sides=(MainSide(COLESLAW),)))
    calls = MagicMock()
    calls.attach_mock(mock_plan_repository.lock_plans, "lock_plans")
    calls.attach_mock(mock_recipe_repository.get_locked, "get_locked")
    calls.attach_mock(mock_plan_repository.save_days, "save_days")

    resp = client.post(_reroll_path(TUE), headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    assert calls.mock_calls == [
        call.lock_plans(local_org_id),  # the one that reads what was bought first (#80)
        call.lock_plans(local_org_id),
        call.get_locked(local_org_id, SOUP_ID, for_change=False),
        call.get_locked(local_org_id, COLESLAW_ID, for_change=False),
        call.save_days(
            local_org_id, PLAN_ID, [PlanDayFields(day=TUE, dinner=_dinner(SOUP_ID, "Soppa", 4, side=COLESLAW))]
        ),
    ]


@pytest.mark.usefixtures("week")
@pytest.mark.parametrize("event", [{"kind": "noDinner"}, {"kind": "needLeftovers", "source_day": MON}])
def test_reroll_of_a_no_dinner_or_leftovers_day_is_422(
    client, mock_plan_repository, mock_event_repository, local_auth_header, event
):
    mock_event_repository.list_between.return_value = [_event(TUE, **event)]

    resp = client.post(_reroll_path(TUE), headers=local_auth_header)

    assert resp.status_code == 422, resp.text
    mock_plan_repository.save_days.assert_not_awaited()


@pytest.mark.usefixtures("week")
def test_reroll_of_a_past_day_is_422_and_of_an_unknown_day_404(client, mock_plan_repository, local_auth_header):
    mock_plan_repository.get.return_value = _with_sunday()
    assert client.post(_reroll_path(date(2026, 12, 13)), headers=local_auth_header).status_code == 422
    assert client.post(_reroll_path(date(2026, 12, 18)), headers=local_auth_header).status_code == 404
    mock_plan_repository.get.return_value = None
    assert client.post(_reroll_path(TUE), headers=local_auth_header).status_code == 404


# ───────── clearPlanDayDinner ─────────


@pytest.mark.usefixtures("week")
@pytest.mark.parametrize("day", [TUE, WED, THU])
def test_clear_empties_the_day_by_hand_without_a_flag(
    client, mock_plan_repository, mock_recipe_repository, local_auth_header, local_org_id, calendar_sync, day
):
    resp = client.delete(_dinner_path(day), headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    mock_plan_repository.save_days.assert_awaited_once_with(
        local_org_id, PLAN_ID, [PlanDayFields(day=day, dinner=None, emptied_by_hand=True)]
    )
    mock_recipe_repository.get_locked.assert_not_awaited()
    calendar_sync.wake.assert_called_once_with(local_org_id)  # the day's calendar entry goes


@pytest.mark.usefixtures("week")
def test_clear_of_a_no_dinner_day_a_past_day_or_an_unknown_day(
    client, mock_plan_repository, mock_event_repository, local_auth_header, calendar_sync
):
    mock_event_repository.list_between.return_value = [_event(TUE, "noDinner")]
    assert client.delete(_dinner_path(TUE), headers=local_auth_header).status_code == 422
    mock_plan_repository.get.return_value = _with_sunday()
    assert client.delete(_dinner_path(date(2026, 12, 13)), headers=local_auth_header).status_code == 422
    assert client.delete(_dinner_path(date(2026, 12, 18)), headers=local_auth_header).status_code == 404
    mock_plan_repository.save_days.assert_not_awaited()
    calendar_sync.wake.assert_not_called()


# ───────── brokenRules ─────────


def test_broken_rules_are_worked_out_as_the_plan_is_read(
    client, mock_plan_repository, mock_recipe_repository, mock_settings_repository, local_auth_header, local_org_id
):
    """Fläskfilé on Monday and Tuesday breaks the recipe gap both ways; Tuesday's 20-minute limit breaks the time; an
    empty day, a leftovers day and a dinner whose recipe is gone break nothing."""
    stored = plan(
        first_day=MON,
        last_day=THU,
        days=(
            PlanDayFields(day=MON, dinner=_dinner(PORK_ID, "Fläskfilé")),
            PlanDayFields(day=TUE, dinner=_dinner(PORK_ID, "Fläskfilé")),
            PlanDayFields(day=WED, dinner=None, emptied_by_hand=True),
            PlanDayFields(day=THU, dinner=_dinner(None, "Borttagen")),
        ),
    )
    mock_plan_repository.find_current.side_effect = lambda household_id, status, today: (
        stored if status == "draft" else None
    )
    mock_plan_repository.cooking_days_around.return_value = [(MON, PORK_ID), (TUE, PORK_ID)]
    _recipes(mock_recipe_repository)
    limits = dict.fromkeys(WEEKDAYS) | {WEEKDAYS[TUE.weekday()]: 20}
    mock_settings_repository.get.return_value = replace(DEFAULT_SETTINGS, max_cooking_minutes=limits)

    resp = client.get("/api/v1/plans/current", headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    assert [day["brokenRules"] for day in resp.json()["draft"]["days"]] == [
        [{"rule": "recipeGap"}],
        [{"rule": "weekdayTime", "maxMinutes": 20, "side": None}, {"rule": "recipeGap"}],
        [],
        [],
    ]
    mock_plan_repository.cooking_days_around.assert_awaited_once_with(
        local_org_id,
        stored,
        date(2026, 11, 30),
        date(2026, 12, 31),
    )


@pytest.mark.usefixtures("save_draft")
def test_create_plan_answers_the_planners_days_without_broken_rules(client, local_auth_header):
    resp = client.post(
        "/api/v1/plans", json={"firstDay": "2026-12-14", "lastDay": "2026-12-15"}, headers=local_auth_header
    )

    assert resp.status_code == 201, resp.text
    assert all(day["brokenRules"] == [] for day in resp.json()["days"])
