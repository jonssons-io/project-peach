"""The plan endpoints through the router, with real auth and mocked repositories. Today is 14 December 2026."""

import uuid
from dataclasses import replace
from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock, call

import pytest

from app.repositories.protocols import (
    IngredientSideFields,
    LockedRecipe,
    PlanDayFields,
    PlanDinnerFields,
    RecipeLineFields,
    RecipeSideFields,
    StoredPlan,
    StoredRecipe,
)
from app.services.settings import DEFAULT_SETTINGS

PLAN_ID = uuid.UUID("7b1e4c2a-9d3f-4a8b-b6e5-2c1d0f9a8e7b")
OTHER_PLAN_ID = uuid.UUID("2a4c6e8f-1b3d-4f5a-8c7e-9d0b1a2c3e4f")
PORK_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")
TACOS_ID = uuid.UUID("00000000-0000-4000-8000-000000000002")


def recipe(recipe_id: uuid.UUID, name: str) -> StoredRecipe:
    return StoredRecipe(
        id=recipe_id,
        name=name,
        servings=4,
        cooking_minutes=30,
        lines=(RecipeLineFields(ingredient_id=uuid.uuid4(), amount=Decimal("1")),),
        instructions=None,
        source_url=None,
        leftover_friendly=False,
        freezable=False,
        special_tags=(),
        main_protein_ingredient_id=None,
        emoji=None,
        is_side=False,
        sides=(),
        protein_ingredient_ids=(),
    )


def plan(
    *, plan_id=PLAN_ID, status="draft", first_day=date(2026, 12, 14), last_day=date(2026, 12, 15), days=None
) -> StoredPlan:
    if days is None:
        days = (
            PlanDayFields(
                day=date(2026, 12, 14), dinner=PlanDinnerFields(recipe_id=PORK_ID, recipe_name="Fläskfilé", servings=4)
            ),
            PlanDayFields(day=date(2026, 12, 15), dinner=None),
        )
    return StoredPlan(id=plan_id, status=status, first_day=first_day, last_day=last_day, days=tuple(days))


@pytest.fixture
def save_draft(mock_plan_repository):
    """replace_draft returns what it was given, as the real one does."""

    async def _replace(household_id, first_day, last_day, days):
        return StoredPlan(id=PLAN_ID, status="draft", first_day=first_day, last_day=last_day, days=tuple(days))

    mock_plan_repository.replace_draft.side_effect = _replace


def find_current(active=None, draft=None):
    async def _find(household_id, status, today):
        return active if status == "active" else draft

    return _find


# ───────── createPlan ─────────


@pytest.mark.usefixtures("save_draft")
def test_create_plan_proposes_each_day_at_the_default_servings(
    client, mock_plan_repository, mock_recipe_repository, local_auth_header, local_org_id
):
    mock_recipe_repository.list_for_planning.return_value = [recipe(PORK_ID, "Fläskfilé"), recipe(TACOS_ID, "Tacos")]

    resp = client.post(
        "/api/v1/plans", json={"firstDay": "2026-12-14", "lastDay": "2026-12-16"}, headers=local_auth_header
    )

    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["id"] == str(PLAN_ID)
    assert body["status"] == "draft"
    assert (body["firstDay"], body["lastDay"]) == ("2026-12-14", "2026-12-16")
    assert [day["date"] for day in body["days"]] == ["2026-12-14", "2026-12-15", "2026-12-16"]
    dinners = [day["dinner"] for day in body["days"]]
    # Two recipes and a 14-day gap: the third day can't get one.
    assert dinners[2] is None
    assert {dinner["recipeName"] for dinner in dinners[:2]} == {"Fläskfilé", "Tacos"}
    assert {dinner["recipeId"] for dinner in dinners[:2]} == {str(PORK_ID), str(TACOS_ID)}
    assert {dinner["servings"] for dinner in dinners[:2]} == {DEFAULT_SETTINGS.default_servings}
    mock_plan_repository.last_planned.assert_awaited_once_with(
        local_org_id, since=date(2026, 11, 30), before=date(2026, 12, 14)
    )


@pytest.mark.usefixtures("save_draft")
def test_create_plan_uses_the_saved_settings_and_looks_back_into_earlier_plans(
    client, mock_plan_repository, mock_recipe_repository, mock_settings_repository, local_auth_header, local_org_id
):
    mock_settings_repository.get.return_value = replace(
        DEFAULT_SETTINGS, default_servings=6, recipe_gap_days=3, protein_gap_days=4, protein_family_gap_days=1
    )
    mock_recipe_repository.list_for_planning.return_value = [recipe(PORK_ID, "Fläskfilé")]
    # Pork was planned on 12 December, so with a 3-day gap it can come back on the 15th.
    mock_plan_repository.last_planned.return_value = {PORK_ID: date(2026, 12, 12)}

    resp = client.post(
        "/api/v1/plans", json={"firstDay": "2026-12-14", "lastDay": "2026-12-15"}, headers=local_auth_header
    )

    assert resp.status_code == 201, resp.text
    assert resp.json()["days"] == [
        {"date": "2026-12-14", "dinner": None, "noSuitableOption": {"reasons": [{"rule": "recipeGap"}]}},
        {
            "date": "2026-12-15",
            "dinner": {
                "recipeId": str(PORK_ID),
                "recipeName": "Fläskfilé",
                "servings": 6,
                "side": None,
                "leftoversOf": None,
                "fromFreezer": [],
            },
            "noSuitableOption": None,
        },
    ]
    # The look-back reaches as far as the longest gap, here the protein gap.
    mock_plan_repository.last_planned.assert_awaited_once_with(
        local_org_id, since=date(2026, 12, 10), before=date(2026, 12, 14)
    )


@pytest.mark.usefixtures("save_draft")
def test_create_plan_locks_the_plans_before_checking_and_replacing_the_draft(
    client, mock_plan_repository, local_auth_header, local_org_id
):
    calls = MagicMock()
    calls.attach_mock(mock_plan_repository.lock_plans, "lock_plans")
    calls.attach_mock(mock_plan_repository.find_current, "find_current")
    calls.attach_mock(mock_plan_repository.replace_draft, "replace_draft")

    resp = client.post(
        "/api/v1/plans", json={"firstDay": "2026-12-14", "lastDay": "2026-12-14"}, headers=local_auth_header
    )

    assert resp.status_code == 201, resp.text
    assert calls.mock_calls[:2] == [
        call.lock_plans(local_org_id),
        call.find_current(local_org_id, "active", date(2026, 12, 14)),
    ]
    assert calls.mock_calls[2] == call.replace_draft(
        local_org_id,
        date(2026, 12, 14),
        date(2026, 12, 14),
        [PlanDayFields(day=date(2026, 12, 14), dinner=None, no_suitable_option=())],
    )


@pytest.mark.usefixtures("save_draft")
def test_create_plan_of_42_days_is_allowed(client, local_auth_header):
    resp = client.post(
        "/api/v1/plans", json={"firstDay": "2026-12-14", "lastDay": "2027-01-24"}, headers=local_auth_header
    )

    assert resp.status_code == 201, resp.text
    assert len(resp.json()["days"]) == 42


@pytest.mark.usefixtures("save_draft")
def test_create_plan_flags_a_day_with_the_rules_that_emptied_it(
    client, mock_recipe_repository, mock_ingredient_repository, mock_settings_repository, local_auth_header
):
    bacon, pork = uuid.uuid4(), uuid.uuid4()
    limits = dict.fromkeys(DEFAULT_SETTINGS.max_cooking_minutes) | {"monday": 45, "tuesday": 45}
    mock_settings_repository.get.return_value = replace(DEFAULT_SETTINGS, max_cooking_minutes=limits)
    mock_ingredient_repository.protein_families.return_value = {bacon: pork}
    mock_recipe_repository.list_for_planning.return_value = [
        replace(recipe(PORK_ID, "Carbonara"), protein_ingredient_ids=(bacon,)),
        replace(recipe(TACOS_ID, "Gryta"), cooking_minutes=90),
    ]

    resp = client.post(
        "/api/v1/plans", json={"firstDay": "2026-12-14", "lastDay": "2026-12-15"}, headers=local_auth_header
    )

    assert resp.status_code == 201, resp.text
    days = resp.json()["days"]
    # Monday and Tuesday allow 45 minutes, so only Carbonara, on Monday. On Tuesday its bacon, pork and the recipe
    # itself are too recent (the default gaps: 7, 2 and 14 days), and Gryta takes 90 minutes.
    assert days[0]["dinner"]["recipeName"] == "Carbonara"
    assert days[0]["noSuitableOption"] is None
    assert days[1]["dinner"] is None
    assert days[1]["noSuitableOption"] == {
        "reasons": [
            {"rule": "weekdayTime", "maxMinutes": 45},
            {"rule": "proteinGap", "ingredientIds": [str(bacon)]},
            {"rule": "proteinFamilyGap", "proteinFamilyIds": [str(pork)]},
            {"rule": "recipeGap"},
        ]
    }


@pytest.mark.usefixtures("save_draft")
def test_create_plan_names_the_proteins_and_families_a_gap_ruled_out(
    client, mock_plan_repository, mock_recipe_repository, mock_ingredient_repository, local_auth_header
):
    bacon, pork = uuid.uuid4(), uuid.uuid4()
    mock_ingredient_repository.protein_families.return_value = {bacon: pork}
    mock_recipe_repository.list_for_planning.return_value = [
        replace(recipe(PORK_ID, "Carbonara"), protein_ingredient_ids=(bacon,))
    ]
    # Another bacon recipe, a side since, was the dinner yesterday.
    side_id = uuid.uuid4()
    mock_plan_repository.last_planned.return_value = {side_id: date(2026, 12, 13)}
    mock_recipe_repository.get.return_value = replace(
        recipe(side_id, "Baconchips"), is_side=True, protein_ingredient_ids=(bacon,)
    )

    resp = client.post(
        "/api/v1/plans", json={"firstDay": "2026-12-14", "lastDay": "2026-12-14"}, headers=local_auth_header
    )

    assert resp.status_code == 201, resp.text
    assert resp.json()["days"][0]["noSuitableOption"] == {
        "reasons": [
            {"rule": "proteinGap", "ingredientIds": [str(bacon)]},
            {"rule": "proteinFamilyGap", "proteinFamilyIds": [str(pork)]},
        ]
    }


@pytest.mark.parametrize(
    ("period", "detail"),
    [
        ({"firstDay": "2026-12-13", "lastDay": "2026-12-20"}, "firstDay is before today (2026-12-14)."),
        ({"firstDay": "2026-12-20", "lastDay": "2026-12-19"}, "lastDay is before firstDay."),
        ({"firstDay": "2026-12-14", "lastDay": "2027-01-25"}, "A plan has at most 42 days."),
    ],
)
def test_create_plan_with_an_invalid_period_is_422(client, mock_plan_repository, local_auth_header, period, detail):
    resp = client.post("/api/v1/plans", json=period, headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.headers["content-type"] == "application/problem+json"
    assert resp.json()["detail"] == detail
    mock_plan_repository.replace_draft.assert_not_awaited()


@pytest.mark.parametrize(
    "period",
    [
        {"firstDay": "2026-12-14"},
        {"firstDay": 1797206400, "lastDay": "2026-12-20"},
        {"firstDay": "2026-12-14T00:00:00", "lastDay": "2026-12-20"},
        {"firstDay": "14/12/2026", "lastDay": "2026-12-20"},
    ],
)
def test_create_plan_with_a_missing_or_malformed_date_is_422(client, mock_plan_repository, local_auth_header, period):
    resp = client.post("/api/v1/plans", json=period, headers=local_auth_header)

    assert resp.status_code == 422
    mock_plan_repository.replace_draft.assert_not_awaited()


def test_create_plan_while_a_plan_is_active_is_409(client, mock_plan_repository, local_auth_header):
    mock_plan_repository.find_current.side_effect = find_current(
        active=plan(status="active", last_day=date(2026, 12, 20))
    )

    resp = client.post(
        "/api/v1/plans", json={"firstDay": "2026-12-21", "lastDay": "2026-12-27"}, headers=local_auth_header
    )

    assert resp.status_code == 409
    assert resp.json()["detail"] == "The household already has an active plan, until 2026-12-20."
    assert resp.json()["code"] == "planActive"
    mock_plan_repository.replace_draft.assert_not_awaited()


# ───────── getCurrentPlans ─────────


def test_get_current_plans_without_plans_is_both_null(client, local_auth_header):
    resp = client.get("/api/v1/plans/current", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == {"active": None, "draft": None}


def test_get_current_plans_returns_the_active_plan_and_the_draft(
    client, mock_plan_repository, local_auth_header, local_org_id
):
    deleted = PlanDayFields(
        day=date(2026, 12, 13), dinner=PlanDinnerFields(recipe_id=None, recipe_name="Gammal gryta", servings=4)
    )
    active = plan(
        plan_id=OTHER_PLAN_ID,
        status="active",
        first_day=date(2026, 12, 13),
        last_day=date(2026, 12, 13),
        days=[deleted],
    )
    mock_plan_repository.find_current.side_effect = find_current(active=active, draft=plan())

    resp = client.get("/api/v1/plans/current", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == {
        "active": {
            "id": str(OTHER_PLAN_ID),
            "firstDay": "2026-12-13",
            "lastDay": "2026-12-13",
            "status": "active",
            "days": [
                {
                    "date": "2026-12-13",
                    "dinner": {
                        "recipeId": None,
                        "recipeName": "Gammal gryta",
                        "servings": 4,
                        "side": None,
                        "leftoversOf": None,
                        "fromFreezer": [],
                    },
                    "noSuitableOption": None,
                }
            ],
        },
        "draft": {
            "id": str(PLAN_ID),
            "firstDay": "2026-12-14",
            "lastDay": "2026-12-15",
            "status": "draft",
            "days": [
                {
                    "date": "2026-12-14",
                    "dinner": {
                        "recipeId": str(PORK_ID),
                        "recipeName": "Fläskfilé",
                        "servings": 4,
                        "side": None,
                        "leftoversOf": None,
                        "fromFreezer": [],
                    },
                    "noSuitableOption": None,
                },
                {"date": "2026-12-15", "dinner": None, "noSuitableOption": None},
            ],
        },
    }
    assert mock_plan_repository.find_current.await_args_list == [
        call(local_org_id, "active", date(2026, 12, 14)),
        call(local_org_id, "draft", date(2026, 12, 14)),
    ]


# ───────── confirmPlan ─────────


def test_confirm_plan_makes_the_draft_active(client, mock_plan_repository, local_auth_header, local_org_id):
    mock_plan_repository.get.return_value = plan()
    mock_plan_repository.activate.return_value = plan(status="active")

    resp = client.post(f"/api/v1/plans/{PLAN_ID}/confirm", headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "active"
    mock_plan_repository.lock_plans.assert_awaited_once_with(local_org_id)
    mock_plan_repository.activate.assert_awaited_once_with(local_org_id, PLAN_ID)


def test_confirm_unknown_plan_is_404(client, local_auth_header):
    resp = client.post(f"/api/v1/plans/{PLAN_ID}/confirm", headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.json()["detail"] == "Plan not found."


def test_confirm_plan_with_a_malformed_id_is_422(client, local_auth_header):
    resp = client.post("/api/v1/plans/not-a-uuid/confirm", headers=local_auth_header)

    assert resp.status_code == 422


def test_confirm_an_active_plan_is_409(client, mock_plan_repository, local_auth_header):
    mock_plan_repository.get.return_value = plan(status="active")

    resp = client.post(f"/api/v1/plans/{PLAN_ID}/confirm", headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.json()["code"] == "planNotDraft"
    mock_plan_repository.activate.assert_not_awaited()


def test_confirm_a_draft_whose_last_day_has_passed_is_422(client, mock_plan_repository, local_auth_header):
    mock_plan_repository.get.return_value = plan(first_day=date(2026, 12, 10), last_day=date(2026, 12, 13), days=[])

    resp = client.post(f"/api/v1/plans/{PLAN_ID}/confirm", headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "The draft's last day (2026-12-13) has passed."
    mock_plan_repository.activate.assert_not_awaited()


def test_confirm_while_another_plan_is_active_is_409(client, mock_plan_repository, local_auth_header):
    mock_plan_repository.get.return_value = plan()
    mock_plan_repository.find_current.side_effect = find_current(
        active=plan(plan_id=OTHER_PLAN_ID, status="active", last_day=date(2026, 12, 14))
    )

    resp = client.post(f"/api/v1/plans/{PLAN_ID}/confirm", headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.json()["detail"] == "The household already has an active plan, until 2026-12-14."
    assert resp.json()["code"] == "planActive"
    mock_plan_repository.activate.assert_not_awaited()


# ───────── deletePlan ─────────


def test_delete_draft_is_204(client, mock_plan_repository, local_auth_header, local_org_id):
    mock_plan_repository.get.return_value = plan()
    mock_plan_repository.delete.return_value = True

    resp = client.delete(f"/api/v1/plans/{PLAN_ID}", headers=local_auth_header)

    assert resp.status_code == 204
    assert resp.content == b""
    mock_plan_repository.lock_plans.assert_awaited_once_with(local_org_id)
    mock_plan_repository.delete.assert_awaited_once_with(local_org_id, PLAN_ID)


def test_delete_active_plan_is_409(client, mock_plan_repository, local_auth_header):
    mock_plan_repository.get.return_value = plan(status="active")

    resp = client.delete(f"/api/v1/plans/{PLAN_ID}", headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.json()["code"] == "planNotDraft"
    mock_plan_repository.delete.assert_not_awaited()


def test_delete_unknown_plan_is_404(client, mock_plan_repository, local_auth_header):
    resp = client.delete(f"/api/v1/plans/{PLAN_ID}", headers=local_auth_header)

    assert resp.status_code == 404
    mock_plan_repository.delete.assert_not_awaited()


# ───────── Sides ─────────

BROCCOLI_ID = uuid.UUID("00000000-0000-4000-8000-0000000000b1")
RICE_ID = uuid.UUID("00000000-0000-4000-8000-0000000000b2")
COLESLAW_ID = uuid.UUID("00000000-0000-4000-8000-0000000000c1")
BROCCOLI = IngredientSideFields(ingredient_id=BROCCOLI_ID)
COLESLAW = RecipeSideFields(recipe_id=COLESLAW_ID)
SIDE_PATH = f"/api/v1/plans/{PLAN_ID}/days/2026-12-14/side"


def locked(recipe_id: uuid.UUID, *, is_side: bool = False) -> LockedRecipe:
    return LockedRecipe(id=recipe_id, name="x", is_side=is_side, freezable=False)


@pytest.mark.usefixtures("save_draft")
def test_create_plan_gives_each_dinner_one_of_its_sides(client, mock_recipe_repository, local_auth_header):
    pork = replace(recipe(PORK_ID, "Fläskfilé"), sides=(BROCCOLI, COLESLAW))
    coleslaw = replace(recipe(COLESLAW_ID, "Coleslaw"), is_side=True)
    mock_recipe_repository.list_for_planning.return_value = [pork]
    mock_recipe_repository.list_sides_for_planning.return_value = [coleslaw]

    resp = client.post(
        "/api/v1/plans", json={"firstDay": "2026-12-14", "lastDay": "2026-12-14"}, headers=local_auth_header
    )

    assert resp.status_code == 201, resp.text
    side = resp.json()["days"][0]["dinner"]["side"]
    assert side in (
        {"kind": "ingredient", "ingredientId": str(BROCCOLI_ID)},
        {"kind": "recipe", "recipeId": str(COLESLAW_ID)},
    )


def _side_plan(mock_plan_repository, *, side=None, days=None):
    days = days or (
        PlanDayFields(
            day=date(2026, 12, 13),
            dinner=PlanDinnerFields(recipe_id=TACOS_ID, recipe_name="Tacos", servings=4),
        ),
        PlanDayFields(
            day=date(2026, 12, 14),
            dinner=PlanDinnerFields(recipe_id=PORK_ID, recipe_name="Fläskfilé", servings=4, side=side),
        ),
        PlanDayFields(day=date(2026, 12, 15), dinner=None),
    )
    mock_plan_repository.get.return_value = plan(first_day=date(2026, 12, 13), last_day=date(2026, 12, 15), days=days)


def _main_with_sides(mock_recipe_repository, *sides):
    mock_recipe_repository.get.return_value = replace(recipe(PORK_ID, "Fläskfilé"), sides=sides)


@pytest.mark.parametrize(
    ("body", "side"),
    [
        ({"kind": "ingredient", "ingredientId": str(BROCCOLI_ID)}, BROCCOLI),
        ({"kind": "recipe", "recipeId": str(COLESLAW_ID)}, COLESLAW),
    ],
)
def test_set_side_stores_one_of_the_recipes_sides(
    client,
    mock_plan_repository,
    mock_recipe_repository,
    mock_ingredient_repository,
    local_auth_header,
    local_org_id,
    body,
    side,
):
    _side_plan(mock_plan_repository)
    _main_with_sides(mock_recipe_repository, BROCCOLI, COLESLAW)
    mock_recipe_repository.get_locked.side_effect = lambda household_id, recipe_id, for_change: locked(recipe_id)
    mock_ingredient_repository.get_locked.return_value = MagicMock()

    resp = client.put(SIDE_PATH, json={"side": body}, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    assert resp.json()["id"] == str(PLAN_ID)
    mock_plan_repository.set_side.assert_awaited_once_with(local_org_id, PLAN_ID, date(2026, 12, 14), side)


def test_set_side_locks_the_plans_then_the_recipe_then_the_side_before_writing(
    client, mock_plan_repository, mock_recipe_repository, local_auth_header, local_org_id
):
    _side_plan(mock_plan_repository)
    _main_with_sides(mock_recipe_repository, COLESLAW)
    mock_recipe_repository.get_locked.side_effect = lambda household_id, recipe_id, for_change: locked(recipe_id)
    calls = MagicMock()
    calls.attach_mock(mock_plan_repository.lock_plans, "lock_plans")
    calls.attach_mock(mock_recipe_repository.get_locked, "get_locked")
    calls.attach_mock(mock_plan_repository.set_side, "set_side")

    resp = client.put(
        SIDE_PATH, json={"side": {"kind": "recipe", "recipeId": str(COLESLAW_ID)}}, headers=local_auth_header
    )

    assert resp.status_code == 200, resp.text
    assert calls.mock_calls == [
        call.lock_plans(local_org_id),
        call.get_locked(local_org_id, PORK_ID, for_change=False),
        call.get_locked(local_org_id, COLESLAW_ID, for_change=False),
        call.set_side(local_org_id, PLAN_ID, date(2026, 12, 14), COLESLAW),
    ]


def test_set_side_to_null_removes_it(
    client, mock_plan_repository, mock_recipe_repository, local_auth_header, local_org_id
):
    _side_plan(mock_plan_repository, side=BROCCOLI)
    mock_recipe_repository.get_locked.return_value = locked(PORK_ID)

    resp = client.put(SIDE_PATH, json={"side": None}, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    mock_plan_repository.set_side.assert_awaited_once_with(local_org_id, PLAN_ID, date(2026, 12, 14), None)


def test_set_side_to_the_current_one_writes_nothing(
    client, mock_plan_repository, mock_recipe_repository, mock_ingredient_repository, local_auth_header
):
    _side_plan(mock_plan_repository, side=BROCCOLI)
    _main_with_sides(mock_recipe_repository, BROCCOLI)
    mock_recipe_repository.get_locked.return_value = locked(PORK_ID)
    mock_ingredient_repository.get_locked.return_value = MagicMock()

    resp = client.put(
        SIDE_PATH, json={"side": {"kind": "ingredient", "ingredientId": str(BROCCOLI_ID)}}, headers=local_auth_header
    )

    assert resp.status_code == 200, resp.text
    assert resp.json()["days"][1]["dinner"]["side"] == {"kind": "ingredient", "ingredientId": str(BROCCOLI_ID)}
    mock_plan_repository.set_side.assert_not_awaited()


@pytest.mark.parametrize(
    "body",
    [
        # Not one of the recipe's sides, although the household has it.
        {"kind": "ingredient", "ingredientId": str(RICE_ID)},
        # An id the household doesn't have.
        {"kind": "recipe", "recipeId": str(uuid.uuid4())},
    ],
)
def test_set_side_that_isnt_one_of_the_recipes_sides_is_422(
    client, mock_plan_repository, mock_recipe_repository, mock_ingredient_repository, local_auth_header, body
):
    _side_plan(mock_plan_repository)
    _main_with_sides(mock_recipe_repository, BROCCOLI, COLESLAW)
    mock_recipe_repository.get_locked.side_effect = lambda household_id, recipe_id, for_change: (
        locked(recipe_id) if recipe_id == PORK_ID else None
    )
    mock_ingredient_repository.get_locked.return_value = MagicMock()

    resp = client.put(SIDE_PATH, json={"side": body}, headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "side is not one of the preferred sides of Fläskfilé."
    mock_plan_repository.set_side.assert_not_awaited()


@pytest.mark.parametrize(
    ("date_", "detail"),
    [
        ("2026-12-13", "2026-12-13 is before today (2026-12-14). Days before today can't change."),
        ("2026-12-15", "2026-12-15 has no dinner, so it has no side."),
    ],
)
def test_set_side_on_a_past_day_or_a_day_without_dinner_is_422(
    client, mock_plan_repository, mock_recipe_repository, local_auth_header, date_, detail
):
    _side_plan(mock_plan_repository)
    mock_recipe_repository.get_locked.return_value = locked(PORK_ID)

    resp = client.put(f"/api/v1/plans/{PLAN_ID}/days/{date_}/side", json={"side": None}, headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == detail
    mock_plan_repository.set_side.assert_not_awaited()


def test_set_side_when_the_recipe_was_deleted_meanwhile_is_422(
    client, mock_plan_repository, mock_recipe_repository, local_auth_header
):
    _side_plan(mock_plan_repository)

    resp = client.put(SIDE_PATH, json={"side": None}, headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "2026-12-14 has no dinner, so it has no side."


def test_set_side_on_an_unknown_plan_is_404(client, local_auth_header):
    resp = client.put(SIDE_PATH, json={"side": None}, headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.json()["detail"] == "Plan not found."


def test_set_side_on_a_date_outside_the_plan_is_404(client, mock_plan_repository, local_auth_header):
    _side_plan(mock_plan_repository)

    resp = client.put(f"/api/v1/plans/{PLAN_ID}/days/2026-12-20/side", json={"side": None}, headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.json()["detail"] == "The plan has no day 2026-12-20: it runs from 2026-12-13 to 2026-12-15."


@pytest.mark.parametrize(
    ("path", "body"),
    [
        (f"/api/v1/plans/{PLAN_ID}/days/1765670400/side", {"side": None}),
        (f"/api/v1/plans/{PLAN_ID}/days/2026-13-01/side", {"side": None}),
        ("/api/v1/plans/not-a-uuid/days/2026-12-14/side", {"side": None}),
        (SIDE_PATH, {}),
        (SIDE_PATH, {"side": {"kind": "vegetable", "ingredientId": str(BROCCOLI_ID)}}),
        (SIDE_PATH, {"side": {"kind": "recipe", "ingredientId": str(BROCCOLI_ID)}}),
    ],
)
def test_set_side_with_a_malformed_request_is_422(client, mock_plan_repository, local_auth_header, path, body):
    resp = client.put(path, json=body, headers=local_auth_header)

    assert resp.status_code == 422
    mock_plan_repository.set_side.assert_not_awaited()


# ───────── getPlanLengthSuggestion ─────────

TENDERLOIN_ID = uuid.UUID("00000000-0000-4000-8000-0000000000a1")
MINCE_ID = uuid.UUID("00000000-0000-4000-8000-0000000000a2")


def protein_recipe(protein_id: uuid.UUID, grams: int, servings: int = 4, *, is_side: bool = False) -> StoredRecipe:
    return replace(
        recipe(uuid.uuid4(), "Recept"),
        servings=servings,
        lines=(RecipeLineFields(ingredient_id=protein_id, amount=Decimal(grams)),),
        protein_ingredient_ids=(protein_id,),
        is_side=is_side,
    )


def test_get_plan_length_suggestion_with_an_empty_freezer_suggests_nothing(
    client, mock_recipe_repository, local_auth_header
):
    resp = client.get("/api/v1/plans/length-suggestion", headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    assert resp.json() == {"days": None, "freezerDinners": 0}
    mock_recipe_repository.list_for_household.assert_not_awaited()


def test_get_plan_length_suggestion_counts_dinners_per_protein_at_the_default_servings(
    client, mock_freezer_pack_repository, mock_recipe_repository, local_auth_header, local_org_id
):
    mock_freezer_pack_repository.protein_totals.return_value = {TENDERLOIN_ID: 2400, MINCE_ID: 1000}
    mock_recipe_repository.list_for_household.return_value = [
        # 150 g and 200 g a serving: the median is 175 g, so 700 g a dinner at 4 servings and 3 dinners.
        protein_recipe(TENDERLOIN_ID, 600),
        protein_recipe(TENDERLOIN_ID, 1200, servings=6),
        # 125 g a serving: 500 g a dinner and 2 dinners.
        protein_recipe(MINCE_ID, 500),
    ]

    resp = client.get("/api/v1/plans/length-suggestion", headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    assert resp.json() == {"days": 5, "freezerDinners": 5}
    mock_freezer_pack_repository.protein_totals.assert_awaited_once_with(local_org_id)
    mock_recipe_repository.list_for_household.assert_awaited_once_with(local_org_id)


def test_get_plan_length_suggestion_uses_the_saved_default_servings(
    client, mock_freezer_pack_repository, mock_recipe_repository, mock_settings_repository, local_auth_header
):
    mock_settings_repository.get.return_value = replace(DEFAULT_SETTINGS, default_servings=2)
    mock_freezer_pack_repository.protein_totals.return_value = {MINCE_ID: 1000}
    mock_recipe_repository.list_for_household.return_value = [protein_recipe(MINCE_ID, 500)]

    resp = client.get("/api/v1/plans/length-suggestion", headers=local_auth_header)

    assert resp.json() == {"days": 4, "freezerDinners": 4}


def test_get_plan_length_suggestion_is_at_most_42_days(
    client, mock_freezer_pack_repository, mock_recipe_repository, local_auth_header
):
    mock_freezer_pack_repository.protein_totals.return_value = {MINCE_ID: 50_000}
    mock_recipe_repository.list_for_household.return_value = [protein_recipe(MINCE_ID, 500)]

    resp = client.get("/api/v1/plans/length-suggestion", headers=local_auth_header)

    assert resp.json() == {"days": 42, "freezerDinners": 100}
