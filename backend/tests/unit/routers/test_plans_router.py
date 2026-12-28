"""The plan endpoints through the router, with real auth and mocked repositories. Today is 14 December 2026."""

import uuid
from dataclasses import replace
from datetime import date
from decimal import Decimal
from unittest.mock import ANY, MagicMock, call

import pytest

from app.repositories.protocols import (
    IngredientSideFields,
    LockedRecipe,
    MainSide,
    PlanDayFields,
    PlanDinnerFields,
    RecipeLineFields,
    RecipeSideFields,
    StoredEvent,
    StoredFreezerPack,
    StoredIngredient,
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
        favourite=False,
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

    async def _replace(household_id, first_day, last_day, days, keep_later_dinners=True, keep_hand_added_dinners=True):
        return StoredPlan(
            id=PLAN_ID,
            status="draft",
            first_day=first_day,
            last_day=last_day,
            days=tuple(days),
            keep_later_dinners=keep_later_dinners,
            keep_hand_added_dinners=keep_hand_added_dinners,
        )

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
        DEFAULT_SETTINGS,
        default_servings=6,
        recipe_gap_days=3,
        favourite_recipe_gap_days=2,
        protein_gap_days=4,
        protein_family_gap_days=1,
    )
    mock_recipe_repository.list_for_planning.return_value = [recipe(PORK_ID, "Fläskfilé")]
    # Pork was planned on 12 December, so with a 3-day gap it can come back on the 15th.
    mock_plan_repository.last_planned.return_value = {PORK_ID: date(2026, 12, 12)}

    resp = client.post(
        "/api/v1/plans", json={"firstDay": "2026-12-14", "lastDay": "2026-12-15"}, headers=local_auth_header
    )

    assert resp.status_code == 201, resp.text
    assert resp.json()["days"] == [
        {
            "date": "2026-12-14",
            "dinner": None,
            "noSuitableOption": {"reasons": [{"rule": "recipeGap"}]},
            "brokenRules": [],
            "swapDates": [],
        },
        {
            "date": "2026-12-15",
            "dinner": {
                "recipeId": str(PORK_ID),
                "recipeName": "Fläskfilé",
                "servings": 6,
                "sides": [],
                "leftoversOf": None,
                "fromFreezer": [],
                "packs": [],
                "extra": None,
            },
            "noSuitableOption": None,
            "brokenRules": [],
            "swapDates": ["2026-12-14"],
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
    # Everything is read after the lock, and the draft is replaced last.
    assert calls.mock_calls[0] == call.lock_plans(local_org_id)
    replaced = next(index for index, mock in enumerate(calls.mock_calls) if mock[0] == "replace_draft")
    reads = [call.find_current(local_org_id, status, date(2026, 12, 14)) for status in ("active", "hand")]
    assert all(mock in reads for mock in calls.mock_calls[1:replaced])
    assert calls.mock_calls[replaced] == call.replace_draft(
        local_org_id,
        date(2026, 12, 14),
        date(2026, 12, 14),
        [PlanDayFields(day=date(2026, 12, 14), dinner=None, no_suitable_option=())],
        True,
        True,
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
            {"rule": "weekdayTime", "maxMinutes": 45, "side": None},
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


@pytest.mark.usefixtures("save_draft")
@pytest.mark.parametrize("keep", [True, False])
def test_create_plan_while_a_plan_is_active_makes_a_draft_that_remembers_keep_later_dinners(
    client, mock_plan_repository, local_auth_header, keep
):
    mock_plan_repository.find_current.side_effect = find_current(
        active=plan(status="active", last_day=date(2026, 12, 20))
    )

    resp = client.post(
        "/api/v1/plans",
        json={"firstDay": "2026-12-21", "lastDay": "2026-12-27", "keepLaterDinners": keep},
        headers=local_auth_header,
    )

    assert resp.status_code == 201, resp.text
    assert resp.json()["keepLaterDinners"] is keep
    assert mock_plan_repository.replace_draft.await_args.args[-2] is keep


@pytest.mark.usefixtures("save_draft")
def test_create_plan_keeps_later_dinners_unless_told_otherwise(client, mock_plan_repository, local_auth_header):
    resp = client.post(
        "/api/v1/plans", json={"firstDay": "2026-12-14", "lastDay": "2026-12-14"}, headers=local_auth_header
    )

    assert resp.status_code == 201, resp.text
    assert resp.json()["keepLaterDinners"] is True


def test_create_plan_with_keep_later_dinners_of_the_wrong_type_is_422(client, mock_plan_repository, local_auth_header):
    resp = client.post(
        "/api/v1/plans",
        json={"firstDay": "2026-12-14", "lastDay": "2026-12-14", "keepLaterDinners": "yes"},
        headers=local_auth_header,
    )

    assert resp.status_code == 422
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
            "keepLaterDinners": None,
            "keepHandAddedDinners": None,
            "days": [
                {
                    "date": "2026-12-13",
                    "dinner": {
                        "recipeId": None,
                        "recipeName": "Gammal gryta",
                        "servings": 4,
                        "sides": [],
                        "leftoversOf": None,
                        "fromFreezer": [],
                        "packs": [],
                        "extra": None,
                    },
                    "noSuitableOption": None,
                    "brokenRules": [],
                    "swapDates": [],
                }
            ],
        },
        "draft": {
            "id": str(PLAN_ID),
            "firstDay": "2026-12-14",
            "lastDay": "2026-12-15",
            "status": "draft",
            "keepLaterDinners": True,
            "keepHandAddedDinners": True,
            "days": [
                {
                    "date": "2026-12-14",
                    "dinner": {
                        "recipeId": str(PORK_ID),
                        "recipeName": "Fläskfilé",
                        "servings": 4,
                        "sides": [],
                        "leftoversOf": None,
                        "fromFreezer": [],
                        "packs": [],
                        "extra": None,
                    },
                    "noSuitableOption": None,
                    "brokenRules": [],
                    "swapDates": ["2026-12-15"],
                },
                {
                    "date": "2026-12-15",
                    "dinner": None,
                    "noSuitableOption": None,
                    "brokenRules": [],
                    "swapDates": [],
                },
            ],
        },
    }
    assert mock_plan_repository.find_current.await_args_list == [
        call(local_org_id, "active", date(2026, 12, 14)),
        call(local_org_id, "draft", date(2026, 12, 14)),
    ]


# ───────── confirmPlan ─────────


def test_confirm_plan_makes_the_draft_active(
    client, mock_plan_repository, local_auth_header, local_org_id, calendar_sync
):
    mock_plan_repository.get.return_value = plan()
    mock_plan_repository.activate.return_value = plan(status="active")

    resp = client.post(f"/api/v1/plans/{PLAN_ID}/confirm", headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "active"
    mock_plan_repository.lock_plans.assert_awaited_with(local_org_id)
    mock_plan_repository.activate.assert_awaited_once_with(
        local_org_id, PLAN_ID, start=date(2026, 12, 14), hand_dropped=()
    )
    calendar_sync.wake.assert_called_once_with(local_org_id)  # the new active plan's calendar entries


def test_confirm_unknown_plan_is_404(client, local_auth_header):
    resp = client.post(f"/api/v1/plans/{PLAN_ID}/confirm", headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.json()["detail"] == "Plan not found."


def test_confirm_plan_with_a_malformed_id_is_422(client, local_auth_header):
    resp = client.post("/api/v1/plans/not-a-uuid/confirm", headers=local_auth_header)

    assert resp.status_code == 422


def test_confirm_an_active_plan_is_409(client, mock_plan_repository, local_auth_header, calendar_sync):
    mock_plan_repository.get.return_value = plan(status="active")

    resp = client.post(f"/api/v1/plans/{PLAN_ID}/confirm", headers=local_auth_header)

    assert resp.status_code == 409
    assert resp.json()["code"] == "planNotDraft"
    mock_plan_repository.activate.assert_not_awaited()
    calendar_sync.wake.assert_not_called()


def test_confirm_a_draft_whose_last_day_has_passed_is_422(client, mock_plan_repository, local_auth_header):
    mock_plan_repository.get.return_value = plan(first_day=date(2026, 12, 10), last_day=date(2026, 12, 13), days=[])

    resp = client.post(f"/api/v1/plans/{PLAN_ID}/confirm", headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "The draft's last day (2026-12-13) has passed."
    mock_plan_repository.activate.assert_not_awaited()


def test_confirm_while_another_plan_is_active_merges_the_draft_into_it(
    client, mock_plan_repository, local_auth_header, local_org_id, calendar_sync
):
    def days(first, last):
        return [PlanDayFields(day=date(2026, 12, n), dinner=None) for n in range(first, last + 1)]

    draft = plan(first_day=date(2026, 12, 21), last_day=date(2026, 12, 22), days=days(21, 22))
    active = plan(
        plan_id=OTHER_PLAN_ID,
        status="active",
        first_day=date(2026, 12, 14),
        last_day=date(2026, 12, 18),
        days=days(14, 18),
    )
    mock_plan_repository.get.return_value = draft
    mock_plan_repository.find_current.side_effect = find_current(active=active)
    mock_plan_repository.merge_draft.return_value = StoredPlan(
        id=OTHER_PLAN_ID,
        status="active",
        first_day=date(2026, 12, 14),
        last_day=date(2026, 12, 22),
        days=(PlanDayFields(day=date(2026, 12, 14), dinner=None),),
    )

    resp = client.post(f"/api/v1/plans/{PLAN_ID}/confirm", headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    assert resp.json()["id"] == str(OTHER_PLAN_ID)
    assert resp.json()["keepLaterDinners"] is None
    (household_id, active_id, draft_id), merged = mock_plan_repository.merge_draft.await_args
    assert (household_id, active_id, draft_id) == (local_org_id, OTHER_PLAN_ID, PLAN_ID)
    assert merged["start"] == date(2026, 12, 21)
    assert (merged["dropped"], merged["hand_dropped"]) == ((), ())
    assert [gap.day for gap in merged["gaps"]] == [date(2026, 12, 19), date(2026, 12, 20)]
    assert (merged["first_day"], merged["last_day"]) == (date(2026, 12, 14), date(2026, 12, 22))
    mock_plan_repository.activate.assert_not_awaited()
    calendar_sync.wake.assert_called_once_with(local_org_id)


# ───────── What a new plan or clearing changes ─────────


@pytest.fixture
def planned(mock_plan_repository):
    """An active plan 14-18 December, hand-added dinners on the 20th and 25th, and a draft 17-21 December that changed
    its copy of the 20th."""

    def days(*numbers):
        return [PlanDayFields(day=date(2026, 12, n), dinner=None) for n in numbers]

    draft = plan(
        first_day=date(2026, 12, 17),
        last_day=date(2026, 12, 21),
        days=[replace(day, copy_edited=day.day.day == 20) for day in days(*range(17, 22))],
    )
    active = plan(plan_id=OTHER_PLAN_ID, status="active", last_day=date(2026, 12, 18), days=days(*range(14, 19)))
    mock_plan_repository.get.return_value = draft
    mock_plan_repository.find_current.side_effect = find_current(active=active, draft=draft)
    mock_plan_repository.get_hand.return_value = plan(
        plan_id=uuid.uuid4(),
        status="hand",
        first_day=date(2026, 12, 20),
        last_day=date(2026, 12, 25),
        days=days(20, 25),
    )
    yield
    # The reads write nothing and make nobody wait.
    for name in ("lock_plans", "merge_draft", "activate", "clear_days", "delete", "replace_draft", "save_days"):
        getattr(mock_plan_repository, name).assert_not_awaited()


@pytest.mark.usefixtures("planned")
def test_start_changes_answers_the_days_in_the_period_and_after_it(client, local_auth_header, calendar_sync):
    resp = client.get("/api/v1/plans/start-changes?firstDay=2026-12-15&lastDay=2026-12-16", headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    assert resp.json() == {
        "replacedDates": ["2026-12-15", "2026-12-16"],
        "laterDates": ["2026-12-17", "2026-12-18"],
        "handAddedDates": [],
    }
    calendar_sync.wake.assert_not_called()


@pytest.mark.usefixtures("planned")
def test_start_changes_answers_the_hand_added_days_in_the_period(client, local_auth_header):
    resp = client.get("/api/v1/plans/start-changes?firstDay=2026-12-19&lastDay=2026-12-24", headers=local_auth_header)

    assert resp.json() == {"replacedDates": [], "laterDates": [], "handAddedDates": ["2026-12-20"]}


@pytest.mark.parametrize(
    ("first", "last", "detail"),
    [
        ("2026-12-13", "2026-12-15", "firstDay is before today (2026-12-14)."),
        ("2026-12-16", "2026-12-15", "lastDay is before firstDay."),
        ("2026-12-14", "2027-12-31", "A plan has at most"),
    ],
)
def test_start_changes_refuses_a_period_as_create_plan_does(client, local_auth_header, first, last, detail):
    read = client.get(f"/api/v1/plans/start-changes?firstDay={first}&lastDay={last}", headers=local_auth_header)
    create = client.post("/api/v1/plans", json={"firstDay": first, "lastDay": last}, headers=local_auth_header)

    assert (read.status_code, create.status_code) == (422, 422)
    assert read.json()["detail"].startswith(detail)
    assert read.json()["detail"] == create.json()["detail"]


@pytest.mark.usefixtures("planned")
def test_confirm_changes_answers_the_draft_and_the_merged_period(client, local_auth_header, calendar_sync):
    resp = client.get(f"/api/v1/plans/{PLAN_ID}/confirm-changes", headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    assert resp.json() == {
        "replacedDates": ["2026-12-17", "2026-12-18"],
        "laterDates": [],
        "handAddedDates": [],
        "editedHandAddedDates": ["2026-12-20"],
        "firstDay": "2026-12-14",
        "lastDay": "2026-12-21",
    }
    calendar_sync.wake.assert_not_called()


@pytest.mark.parametrize(
    ("stored", "status"),
    [
        (None, 404),
        (plan(status="active"), 409),
        (plan(first_day=date(2026, 12, 10), last_day=date(2026, 12, 13), days=[]), 422),
    ],
)
def test_confirm_changes_is_refused_as_confirming_is(client, mock_plan_repository, local_auth_header, stored, status):
    mock_plan_repository.get.return_value = stored

    read = client.get(f"/api/v1/plans/{PLAN_ID}/confirm-changes", headers=local_auth_header)
    confirm = client.post(f"/api/v1/plans/{PLAN_ID}/confirm", headers=local_auth_header)

    assert (read.status_code, confirm.status_code) == (status, status)
    assert read.json()["detail"] == confirm.json()["detail"]
    assert read.json().get("code") == confirm.json().get("code")


@pytest.mark.usefixtures("planned")
def test_clear_changes_answers_the_days_from_today_and_the_draft(client, mock_plan_repository, local_auth_header):
    mock_plan_repository.today.return_value = date(2026, 12, 16)

    resp = client.get("/api/v1/plans/current/clear-changes", headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    assert resp.json() == {"removedDates": ["2026-12-16", "2026-12-17", "2026-12-18"], "deletesDraft": True}


def test_clear_changes_with_nothing_planned_is_empty(client, local_auth_header):
    resp = client.get("/api/v1/plans/current/clear-changes", headers=local_auth_header)

    assert resp.json() == {"removedDates": [], "deletesDraft": False}


# ───────── deletePlan ─────────


def test_delete_draft_is_204(client, mock_plan_repository, local_auth_header, local_org_id, calendar_sync):
    mock_plan_repository.get.return_value = plan()
    mock_plan_repository.delete.return_value = True

    resp = client.delete(f"/api/v1/plans/{PLAN_ID}", headers=local_auth_header)

    assert resp.status_code == 204
    assert resp.content == b""
    mock_plan_repository.lock_plans.assert_awaited_once_with(local_org_id)
    mock_plan_repository.delete.assert_awaited_once_with(local_org_id, PLAN_ID)
    calendar_sync.wake.assert_called_once_with(local_org_id)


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
SIDES_PATH = f"/api/v1/plans/{PLAN_ID}/days/2026-12-14/sides"


def _one(side) -> tuple:
    return () if side is None else (side,)


def locked(recipe_id: uuid.UUID, *, is_side: bool = False) -> LockedRecipe:
    return LockedRecipe(id=recipe_id, name="x", is_side=is_side, freezable=False)


@pytest.mark.usefixtures("save_draft")
def test_create_plan_gives_each_dinner_one_of_its_sides(client, mock_recipe_repository, local_auth_header):
    pork = replace(recipe(PORK_ID, "Fläskfilé"), sides=(MainSide(BROCCOLI), MainSide(COLESLAW)))
    coleslaw = replace(recipe(COLESLAW_ID, "Coleslaw"), is_side=True)
    mock_recipe_repository.list_for_planning.return_value = [pork]
    mock_recipe_repository.list_sides_for_planning.return_value = [coleslaw]
    mock_recipe_repository.list_for_household.return_value = [coleslaw, pork]

    resp = client.post(
        "/api/v1/plans", json={"firstDay": "2026-12-14", "lastDay": "2026-12-14"}, headers=local_auth_header
    )

    assert resp.status_code == 201, resp.text
    assert resp.json()["days"][0]["dinner"]["sides"] in (
        [
            {
                "kind": "ingredient",
                "ingredientId": str(BROCCOLI_ID),
                "always": False,
                "amount": None,
                "leftovers": False,
                "needsCooking": False,
                "canBeLeftovers": False,
            }
        ],
        [
            {
                "kind": "recipe",
                "recipeId": str(COLESLAW_ID),
                "always": False,
                "servings": 4.0,
                "leftovers": False,
                "needsCooking": True,
                "canBeLeftovers": False,
            }
        ],
    )


def _side_plan(mock_plan_repository, *, side=None, days=None):
    days = days or (
        PlanDayFields(
            day=date(2026, 12, 13),
            dinner=PlanDinnerFields(recipe_id=TACOS_ID, recipe_name="Tacos", servings=4),
        ),
        PlanDayFields(
            day=date(2026, 12, 14),
            dinner=PlanDinnerFields(recipe_id=PORK_ID, recipe_name="Fläskfilé", servings=4, sides=_one(side)),
        ),
        PlanDayFields(day=date(2026, 12, 15), dinner=None),
    )
    mock_plan_repository.get.return_value = plan(first_day=date(2026, 12, 13), last_day=date(2026, 12, 15), days=days)


def _main_sides(sides) -> tuple[MainSide, ...]:
    """Varied sides without amounts, unless a MainSide says otherwise."""
    return tuple(side if isinstance(side, MainSide) else MainSide(side) for side in sides)


def _main_with_sides(mock_recipe_repository, *sides):
    """Fläskfilé with these sides, read on its own and in the household's list."""
    main = replace(recipe(PORK_ID, "Fläskfilé"), sides=_main_sides(sides))
    mock_recipe_repository.get.return_value = main
    mock_recipe_repository.list_for_household.return_value = [main]


@pytest.mark.parametrize(
    ("body", "side"),
    [
        ({"kind": "ingredient", "ingredientId": str(BROCCOLI_ID)}, BROCCOLI),
        ({"kind": "recipe", "recipeId": str(COLESLAW_ID)}, COLESLAW),
    ],
)
def test_set_sides_stores_one_of_the_recipes_sides(
    client,
    mock_plan_repository,
    mock_recipe_repository,
    mock_ingredient_repository,
    local_auth_header,
    local_org_id,
    calendar_sync,
    body,
    side,
):
    _side_plan(mock_plan_repository)
    _main_with_sides(mock_recipe_repository, BROCCOLI, COLESLAW)
    mock_recipe_repository.get_locked.side_effect = lambda household_id, recipe_id, for_change: locked(recipe_id)
    mock_ingredient_repository.get_locked.return_value = MagicMock()

    resp = client.put(SIDES_PATH, json={"sides": [body]}, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    assert resp.json()["id"] == str(PLAN_ID)
    mock_plan_repository.set_sides.assert_awaited_once_with(local_org_id, PLAN_ID, date(2026, 12, 14), [side])
    calendar_sync.wake.assert_called_once_with(local_org_id)  # the side is in the day's calendar entry


def test_set_sides_locks_the_plans_then_the_recipe_then_the_side_before_writing(
    client, mock_plan_repository, mock_recipe_repository, local_auth_header, local_org_id
):
    _side_plan(mock_plan_repository)
    _main_with_sides(mock_recipe_repository, COLESLAW)
    mock_recipe_repository.get_locked.side_effect = lambda household_id, recipe_id, for_change: locked(recipe_id)
    calls = MagicMock()
    calls.attach_mock(mock_plan_repository.lock_plans, "lock_plans")
    calls.attach_mock(mock_recipe_repository.get_locked, "get_locked")
    calls.attach_mock(mock_plan_repository.set_sides, "set_sides")

    resp = client.put(
        SIDES_PATH, json={"sides": [{"kind": "recipe", "recipeId": str(COLESLAW_ID)}]}, headers=local_auth_header
    )

    assert resp.status_code == 200, resp.text
    assert calls.mock_calls == [
        call.lock_plans(local_org_id),  # the one that reads what was bought first (#80)
        call.lock_plans(local_org_id),
        call.get_locked(local_org_id, PORK_ID, for_change=False),
        call.get_locked(local_org_id, COLESLAW_ID, for_change=False),
        call.set_sides(local_org_id, PLAN_ID, date(2026, 12, 14), [COLESLAW]),
    ]


def test_set_sides_to_none_removes_them(
    client, mock_plan_repository, mock_recipe_repository, local_auth_header, local_org_id
):
    _side_plan(mock_plan_repository, side=BROCCOLI)
    _main_with_sides(mock_recipe_repository, BROCCOLI)
    mock_recipe_repository.get_locked.return_value = locked(PORK_ID)

    resp = client.put(SIDES_PATH, json={"sides": []}, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    mock_plan_repository.set_sides.assert_awaited_once_with(local_org_id, PLAN_ID, date(2026, 12, 14), [])


def test_set_sides_to_the_current_one_writes_nothing(
    client, mock_plan_repository, mock_recipe_repository, mock_ingredient_repository, local_auth_header, calendar_sync
):
    _side_plan(mock_plan_repository, side=BROCCOLI)
    _main_with_sides(mock_recipe_repository, BROCCOLI)
    mock_recipe_repository.get_locked.return_value = locked(PORK_ID)
    mock_ingredient_repository.get_locked.return_value = MagicMock()

    resp = client.put(
        SIDES_PATH,
        json={"sides": [{"kind": "ingredient", "ingredientId": str(BROCCOLI_ID)}]},
        headers=local_auth_header,
    )

    assert resp.status_code == 200, resp.text
    assert resp.json()["days"][1]["dinner"]["sides"] == [
        {
            "kind": "ingredient",
            "ingredientId": str(BROCCOLI_ID),
            "always": False,
            "amount": None,
            "leftovers": False,
            "needsCooking": False,
            "canBeLeftovers": False,
        }
    ]
    mock_plan_repository.set_sides.assert_not_awaited()
    calendar_sync.wake.assert_not_called()


@pytest.mark.parametrize(
    "body",
    [
        # Not one of the recipe's sides, although the household has it.
        {"kind": "ingredient", "ingredientId": str(RICE_ID)},
        # An id the household doesn't have.
        {"kind": "recipe", "recipeId": str(uuid.uuid4())},
    ],
)
def test_set_sides_that_isnt_one_of_the_recipes_sides_is_422(
    client, mock_plan_repository, mock_recipe_repository, mock_ingredient_repository, local_auth_header, body
):
    _side_plan(mock_plan_repository)
    _main_with_sides(mock_recipe_repository, BROCCOLI, COLESLAW)
    mock_recipe_repository.get_locked.side_effect = lambda household_id, recipe_id, for_change: (
        locked(recipe_id) if recipe_id == PORK_ID else None
    )
    mock_ingredient_repository.get_locked.return_value = MagicMock()

    resp = client.put(SIDES_PATH, json={"sides": [body]}, headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "sides[0] is not one of the sides of Fläskfilé."
    mock_plan_repository.set_sides.assert_not_awaited()


@pytest.mark.parametrize(
    ("date_", "detail"),
    [
        ("2026-12-13", "2026-12-13 is before today (2026-12-14). Days before today can't change."),
        ("2026-12-15", "2026-12-15 has no dinner, so it has no side."),
    ],
)
def test_set_sides_on_a_past_day_or_a_day_without_dinner_is_422(
    client, mock_plan_repository, mock_recipe_repository, local_auth_header, date_, detail
):
    _side_plan(mock_plan_repository)
    mock_recipe_repository.get_locked.return_value = locked(PORK_ID)

    resp = client.put(f"/api/v1/plans/{PLAN_ID}/days/{date_}/sides", json={"sides": []}, headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == detail
    mock_plan_repository.set_sides.assert_not_awaited()


def test_set_sides_when_the_recipe_was_deleted_meanwhile_is_422(
    client, mock_plan_repository, mock_recipe_repository, local_auth_header
):
    _side_plan(mock_plan_repository)

    resp = client.put(SIDES_PATH, json={"sides": []}, headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == "2026-12-14 has no dinner, so it has no side."


def test_set_sides_on_an_unknown_plan_is_404(client, local_auth_header):
    resp = client.put(SIDES_PATH, json={"sides": []}, headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.json()["detail"] == "Plan not found."


def test_set_sides_on_a_date_outside_the_plan_is_404(client, mock_plan_repository, local_auth_header):
    _side_plan(mock_plan_repository)

    resp = client.put(f"/api/v1/plans/{PLAN_ID}/days/2026-12-20/sides", json={"sides": []}, headers=local_auth_header)

    assert resp.status_code == 404
    assert resp.json()["detail"] == "The plan has no day 2026-12-20: it runs from 2026-12-13 to 2026-12-15."


@pytest.mark.parametrize(
    ("path", "body"),
    [
        (f"/api/v1/plans/{PLAN_ID}/days/1765670400/sides", {"sides": []}),
        (f"/api/v1/plans/{PLAN_ID}/days/2026-13-01/sides", {"sides": []}),
        ("/api/v1/plans/not-a-uuid/days/2026-12-14/sides", {"sides": []}),
        (SIDES_PATH, {}),
        (SIDES_PATH, {"sides": [{"kind": "vegetable", "ingredientId": str(BROCCOLI_ID)}]}),
        (SIDES_PATH, {"sides": [{"kind": "recipe", "ingredientId": str(BROCCOLI_ID)}]}),
    ],
)
def test_set_sides_with_a_malformed_request_is_422(client, mock_plan_repository, local_auth_header, path, body):
    resp = client.put(path, json=body, headers=local_auth_header)

    assert resp.status_code == 422
    mock_plan_repository.set_sides.assert_not_awaited()


# ───────── Several sides (#337) ─────────

MASH_ID = uuid.UUID("00000000-0000-4000-8000-0000000000c2")
RICE = IngredientSideFields(ingredient_id=RICE_ID)
MASH = RecipeSideFields(recipe_id=MASH_ID)


def _ref(side) -> dict:
    if isinstance(side, IngredientSideFields):
        return {"kind": "ingredient", "ingredientId": str(side.ingredient_id)}
    return {"kind": "recipe", "recipeId": str(side.recipe_id)}


@pytest.fixture
def jerk_pork(mock_plan_repository, mock_recipe_repository, mock_ingredient_repository):
    """A main for 3 with broccoli and rice as varied sides, and mash and coleslaw (5 servings, no cooking) always
    served. Answers a function that gives the plan's 14 December dinner some sides."""
    main = replace(
        recipe(PORK_ID, "Jerk Pork"),
        servings=3,
        sides=(
            MainSide(BROCCOLI, amount=Decimal(400)),
            MainSide(MASH, always=True),
            MainSide(RICE),
            MainSide(COLESLAW, always=True, servings=5),
        ),
    )
    mash = replace(recipe(MASH_ID, "Mos"), is_side=True)
    coleslaw = replace(recipe(COLESLAW_ID, "Coleslaw"), is_side=True, cooking_minutes=0)
    mock_recipe_repository.get.return_value = main
    mock_recipe_repository.list_for_household.return_value = [coleslaw, main, mash]
    mock_recipe_repository.get_locked.side_effect = lambda household_id, recipe_id, for_change: locked(recipe_id)
    mock_ingredient_repository.get_locked.return_value = MagicMock()

    def day_with(*sides, servings=6):
        dinner = PlanDinnerFields(recipe_id=PORK_ID, recipe_name="Jerk Pork", servings=servings, sides=sides)
        _side_plan(mock_plan_repository, days=(PlanDayFields(day=date(2026, 12, 14), dinner=dinner),))

    return day_with


def _day_14(plan_json) -> dict:
    return next(day for day in plan_json["days"] if day["date"] == "2026-12-14")["dinner"]


def test_a_dinner_shows_every_side_with_what_the_day_makes_of_it(client, local_auth_header, jerk_pork):
    jerk_pork(BROCCOLI, COLESLAW, MASH)

    resp = client.put(
        SIDES_PATH, json={"sides": [_ref(MASH), _ref(COLESLAW), _ref(BROCCOLI)]}, headers=local_auth_header
    )

    assert resp.status_code == 200, resp.text
    dinner = _day_14(resp.json())
    # The always served ones first, each group in the recipe's order: 3 portions cooked as 6 make 10 of the coleslaw.
    assert dinner["sides"] == [
        {
            **_ref(MASH),
            "always": True,
            "servings": 6.0,
            "leftovers": False,
            "needsCooking": True,
            "canBeLeftovers": False,
        },
        {
            **_ref(COLESLAW),
            "always": True,
            "servings": 10.0,
            "leftovers": False,
            "needsCooking": False,
            "canBeLeftovers": False,
        },
        {
            **_ref(BROCCOLI),
            "always": False,
            "amount": 800.0,
            "leftovers": False,
            "needsCooking": False,
            "canBeLeftovers": False,
        },
    ]


def test_what_a_day_makes_can_be_fractional_and_a_side_without_an_amount_has_none(client, local_auth_header, jerk_pork):
    jerk_pork(COLESLAW, RICE, servings=4)

    dinner = _day_14(
        client.put(SIDES_PATH, json={"sides": [_ref(COLESLAW), _ref(RICE)]}, headers=local_auth_header).json()
    )

    assert dinner["sides"] == [
        {
            **_ref(COLESLAW),
            "always": True,
            "servings": 6.6667,
            "leftovers": False,
            "needsCooking": False,
            "canBeLeftovers": False,
        },
        {
            **_ref(RICE),
            "always": False,
            "amount": None,
            "leftovers": False,
            "needsCooking": False,
            "canBeLeftovers": False,
        },
    ]


@pytest.mark.parametrize(
    ("now", "sent"),
    [
        ((MASH, COLESLAW, BROCCOLI), [MASH, RICE]),
        ((MASH, COLESLAW, BROCCOLI), []),
        ((), [COLESLAW]),
        # Two varied ones, after a recipe edit: either can go, and both can stay while another side changes.
        ((BROCCOLI, RICE), [RICE]),
        ((BROCCOLI, RICE), [BROCCOLI]),
        ((BROCCOLI, RICE), [BROCCOLI, RICE, MASH]),
    ],
)
def test_set_sides_replaces_the_days_sides(
    client, mock_plan_repository, local_auth_header, local_org_id, calendar_sync, jerk_pork, now, sent
):
    jerk_pork(*now)

    resp = client.put(SIDES_PATH, json={"sides": [_ref(side) for side in sent]}, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    mock_plan_repository.set_sides.assert_awaited_once_with(local_org_id, PLAN_ID, date(2026, 12, 14), sent)
    calendar_sync.wake.assert_called_once_with(local_org_id)


def test_set_sides_to_the_ones_the_day_has_writes_nothing_and_ignores_what_a_read_side_also_holds(
    client, mock_plan_repository, local_auth_header, calendar_sync, jerk_pork
):
    jerk_pork(MASH, BROCCOLI)
    sides = [
        {
            **_ref(BROCCOLI),
            "always": True,
            "amount": 1,
            "leftovers": False,
            "needsCooking": True,
            "canBeLeftovers": False,
        },
        {
            **_ref(MASH),
            "always": True,
            "servings": 6.0,
            "leftovers": False,
            "needsCooking": False,
            "canBeLeftovers": False,
        },
    ]

    resp = client.put(SIDES_PATH, json={"sides": sides}, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    mock_plan_repository.set_sides.assert_not_awaited()
    calendar_sync.wake.assert_not_called()


@pytest.mark.parametrize(
    ("now", "sent", "detail"),
    [
        ((), [MASH, MASH], "sides[1] is already in the list. Each side is listed once."),
        (
            (),
            [MASH, IngredientSideFields(ingredient_id=PORK_ID)],
            "sides[1] is not one of the sides of Jerk Pork.",
        ),
        ((), [BROCCOLI, RICE], "A dinner has at most one varied side (one with always false on the recipe)."),
        ((BROCCOLI,), [BROCCOLI, RICE], "A dinner has at most one varied side (one with always false on the recipe)."),
    ],
)
def test_set_sides_that_break_the_rules_are_422(
    client, mock_plan_repository, local_auth_header, jerk_pork, now, sent, detail
):
    jerk_pork(*now)

    resp = client.put(SIDES_PATH, json={"sides": [_ref(side) for side in sent]}, headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["detail"] == detail
    mock_plan_repository.set_sides.assert_not_awaited()


def test_set_dinner_gives_the_always_served_sides_and_drops_one_deleted_meanwhile(
    client, mock_plan_repository, mock_recipe_repository, mock_ingredient_repository, local_auth_header
):
    mock_plan_repository.get.return_value = plan(first_day=date(2026, 12, 13), days=_three_days())
    mock_recipe_repository.get_locked.side_effect = lambda household_id, recipe_id, for_change: (
        None if recipe_id == MASH_ID else locked(recipe_id)
    )
    mock_ingredient_repository.get_locked.return_value = MagicMock()
    sides = (MainSide(MASH, always=True), MainSide(BROCCOLI), MainSide(COLESLAW, always=True))
    _recipes(mock_recipe_repository, replace(recipe(SOUP_ID, "Soppa"), sides=sides))

    resp = client.put(DINNER_PATH, json={"recipeId": str(SOUP_ID)}, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    [placed] = mock_plan_repository.save_days.await_args.args[2]
    assert placed.dinner.sides == (COLESLAW, BROCCOLI)


# ───────── getPlanLengthSuggestion ─────────

TENDERLOIN_ID = uuid.UUID("00000000-0000-4000-8000-0000000000a1")
MINCE_ID = uuid.UUID("00000000-0000-4000-8000-0000000000a2")


def protein_recipe(protein_id: uuid.UUID, grams: int, servings: int = 4, *, is_side: bool = False) -> StoredRecipe:
    return replace(
        recipe(uuid.uuid4(), "Recept"),
        servings=servings,
        lines=(RecipeLineFields(ingredient_id=protein_id, amount=Decimal(grams)),),
        protein_ingredient_ids=(protein_id,),
        favourite=False,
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


# ───────── The empty-slot picker: listSlotCandidates and setPlanDayDinner ─────────

BACON_ID = uuid.UUID("00000000-0000-4000-8000-0000000000d1")
PORK_FAMILY_ID = uuid.UUID("00000000-0000-4000-8000-0000000000f1")
SOUP_ID = uuid.UUID("00000000-0000-4000-8000-000000000003")
CRAYFISH_ID = uuid.UUID("00000000-0000-4000-8000-000000000004")
CANDIDATES_PATH = f"/api/v1/plans/{PLAN_ID}/days/2026-12-15/candidates"
DINNER_PATH = f"/api/v1/plans/{PLAN_ID}/days/2026-12-15/dinner"


def _with_bacon(stored: StoredRecipe) -> StoredRecipe:
    return replace(stored, main_protein_ingredient_id=BACON_ID, protein_ingredient_ids=(BACON_ID,))


def _picker_recipes(mock_recipe_repository, mock_ingredient_repository):
    """Sorted by name, as the repository lists them: a side, a special recipe, a long bacon recipe and a soup."""
    mock_recipe_repository.list_for_household.return_value = [
        replace(recipe(COLESLAW_ID, "Coleslaw"), is_side=True),
        _with_bacon(replace(recipe(PORK_ID, "Fläskfilé"), cooking_minutes=90)),
        replace(recipe(CRAYFISH_ID, "Kräftor"), special_tags=("Kräftor",)),
        recipe(SOUP_ID, "Soppa"),
        _with_bacon(recipe(TACOS_ID, "Tacos")),
    ]
    mock_ingredient_repository.protein_families.return_value = {BACON_ID: PORK_FAMILY_ID}


def test_candidates_lists_every_main_with_its_broken_rules_fewest_first_then_by_name(
    client,
    mock_plan_repository,
    mock_recipe_repository,
    mock_ingredient_repository,
    mock_settings_repository,
    local_auth_header,
    local_org_id,
):
    stored = plan()
    mock_plan_repository.get.return_value = stored
    _picker_recipes(mock_recipe_repository, mock_ingredient_repository)
    settings = replace(
        DEFAULT_SETTINGS,
        max_cooking_minutes=DEFAULT_SETTINGS.max_cooking_minutes | {"tuesday": 60},
        protein_gap_days=7,
        protein_family_gap_days=2,
        recipe_gap_days=14,
    )
    mock_settings_repository.get.return_value = settings
    # Fläskfilé the day before (Monday 14th), and Tacos three days after.
    mock_plan_repository.cooking_days_around.return_value = [
        (date(2026, 12, 14), PORK_ID),
        (date(2026, 12, 18), TACOS_ID),
    ]

    resp = client.get(CANDIDATES_PATH, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    bacon = {"rule": "proteinGap", "ingredientIds": [str(BACON_ID)]}
    family = {"rule": "proteinFamilyGap", "proteinFamilyIds": [str(PORK_FAMILY_ID)]}
    assert resp.json() == [
        {"recipeId": str(SOUP_ID), "brokenRules": [], "coverage": "none", "packs": []},
        {
            "recipeId": str(CRAYFISH_ID),
            "brokenRules": [{"rule": "specialRecipe", "tags": ["Kräftor"]}],
            "coverage": "none",
            "packs": [],
        },
        {
            "recipeId": str(TACOS_ID),
            "brokenRules": [bacon, family, {"rule": "recipeGap"}],
            "coverage": "none",
            "packs": [],
        },
        {
            "recipeId": str(PORK_ID),
            "brokenRules": [
                {"rule": "weekdayTime", "maxMinutes": 60, "side": None},
                bacon,
                family,
                {"rule": "recipeGap"},
            ],
            "coverage": "none",
            "packs": [],
        },
    ]
    mock_plan_repository.cooking_days_around.assert_awaited_once_with(
        local_org_id, stored, date(2026, 12, 1), date(2026, 12, 29)
    )
    mock_plan_repository.lock_plans.assert_not_awaited()


@pytest.mark.parametrize(
    ("protein", "expected"),
    [(str(BACON_ID), [TACOS_ID, PORK_ID]), ("none", [SOUP_ID, CRAYFISH_ID]), (str(uuid.uuid4()), [])],
)
def test_candidates_filtered_by_main_protein(
    client,
    mock_plan_repository,
    mock_recipe_repository,
    mock_ingredient_repository,
    local_auth_header,
    protein,
    expected,
):
    mock_plan_repository.get.return_value = plan()
    _picker_recipes(mock_recipe_repository, mock_ingredient_repository)
    mock_plan_repository.cooking_days_around.return_value = [(date(2026, 12, 14), PORK_ID)]

    resp = client.get(CANDIDATES_PATH, params={"protein": protein}, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    assert [candidate["recipeId"] for candidate in resp.json()] == [str(recipe_id) for recipe_id in expected]


@pytest.mark.parametrize("protein", ["", "NONE", "123"])
def test_candidates_with_a_protein_that_is_no_id_and_not_none_is_422(
    client, mock_plan_repository, local_auth_header, protein
):
    mock_plan_repository.get.return_value = plan()

    resp = client.get(CANDIDATES_PATH, params={"protein": protein}, headers=local_auth_header)

    assert resp.status_code == 422, resp.text
    assert resp.headers["content-type"] == "application/problem+json"


def test_candidates_count_a_recipe_that_became_a_side_with_its_protein(
    client,
    mock_plan_repository,
    mock_recipe_repository,
    mock_ingredient_repository,
    mock_settings_repository,
    local_auth_header,
):
    mock_plan_repository.get.return_value = plan()
    mock_recipe_repository.list_for_household.return_value = [
        _with_bacon(replace(recipe(COLESLAW_ID, "Baconsallad"), is_side=True)),
        _with_bacon(recipe(TACOS_ID, "Tacos")),
    ]
    mock_ingredient_repository.protein_families.return_value = {BACON_ID: PORK_FAMILY_ID}
    mock_settings_repository.get.return_value = replace(DEFAULT_SETTINGS, protein_gap_days=7, protein_family_gap_days=0)
    mock_plan_repository.cooking_days_around.return_value = [(date(2026, 12, 14), COLESLAW_ID)]

    resp = client.get(CANDIDATES_PATH, headers=local_auth_header)

    assert resp.json() == [
        {
            "recipeId": str(TACOS_ID),
            "brokenRules": [{"rule": "proteinGap", "ingredientIds": [str(BACON_ID)]}],
            "coverage": "none",
            "packs": [],
        }
    ]


def test_candidates_on_an_unknown_plan_or_a_date_outside_it_is_404(client, mock_plan_repository, local_auth_header):
    assert client.get(CANDIDATES_PATH, headers=local_auth_header).status_code == 404
    mock_plan_repository.get.return_value = plan()
    outside = f"/api/v1/plans/{PLAN_ID}/days/2026-12-16/candidates"
    resp = client.get(outside, headers=local_auth_header)
    assert resp.status_code == 404, resp.text
    assert "2026-12-14 to 2026-12-15" in resp.json()["detail"]


def test_candidates_follow_the_days_limited_time_and_special_events(
    client,
    mock_plan_repository,
    mock_recipe_repository,
    mock_ingredient_repository,
    mock_event_repository,
    local_auth_header,
):
    mock_plan_repository.get.return_value = plan()
    _picker_recipes(mock_recipe_repository, mock_ingredient_repository)
    mock_event_repository.list_between.return_value = [
        StoredEvent(id=uuid.uuid4(), day=date(2026, 12, 15), kind="limitedTime", note=None, max_minutes=20),
        StoredEvent(id=uuid.uuid4(), day=date(2026, 12, 15), kind="special", note=None, tag="kräftor"),
    ]

    resp = client.get(CANDIDATES_PATH, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    too_long = {"rule": "limitedTime", "maxMinutes": 20, "side": None}
    missing = {"rule": "missingTag", "tag": "kräftor"}
    assert resp.json() == [
        {"recipeId": str(CRAYFISH_ID), "brokenRules": [too_long], "coverage": "none", "packs": []},
        {"recipeId": str(PORK_ID), "brokenRules": [too_long, missing], "coverage": "none", "packs": []},
        {"recipeId": str(SOUP_ID), "brokenRules": [too_long, missing], "coverage": "none", "packs": []},
        {"recipeId": str(TACOS_ID), "brokenRules": [too_long, missing], "coverage": "none", "packs": []},
    ]
    mock_event_repository.list_between.assert_any_await(ANY, date(2026, 12, 14), date(2026, 12, 15))


def test_candidates_are_listed_for_a_day_before_today_too(client, mock_plan_repository, local_auth_header):
    mock_plan_repository.get.return_value = plan(first_day=date(2026, 12, 13), days=_three_days())

    resp = client.get(f"/api/v1/plans/{PLAN_ID}/days/2026-12-13/candidates", headers=local_auth_header)

    assert resp.status_code == 200, resp.text


def _three_days(side=None):
    return (
        PlanDayFields(
            day=date(2026, 12, 13), dinner=PlanDinnerFields(recipe_id=TACOS_ID, recipe_name="Tacos", servings=4)
        ),
        PlanDayFields(
            day=date(2026, 12, 14),
            dinner=PlanDinnerFields(recipe_id=PORK_ID, recipe_name="Fläskfilé", servings=4, sides=_one(side)),
        ),
        PlanDayFields(day=date(2026, 12, 15), dinner=None, no_suitable_option=()),
    )


def _lockable(mock_recipe_repository, mock_ingredient_repository, *, sides=frozenset({COLESLAW_ID})):
    mock_recipe_repository.get_locked.side_effect = lambda household_id, recipe_id, for_change: locked(
        recipe_id, is_side=recipe_id in sides
    )
    mock_ingredient_repository.get_locked.return_value = MagicMock()


def _recipes(mock_recipe_repository, *recipes):
    """The household's recipes, as list_for_household gives them: Coleslaw, Fläskfilé and Tacos, plus these."""
    mock_recipe_repository.list_for_household.return_value = [
        replace(recipe(COLESLAW_ID, "Coleslaw"), is_side=True),
        recipe(PORK_ID, "Fläskfilé"),
        recipe(TACOS_ID, "Tacos"),
        *recipes,
    ]


def _placed(day, recipe_id, name, servings, side=None):
    return [
        PlanDayFields(
            day=day,
            dinner=PlanDinnerFields(recipe_id=recipe_id, recipe_name=name, servings=servings, sides=_one(side)),
        )
    ]


def test_set_dinner_places_the_recipe_at_the_default_servings_and_clears_the_flag(
    client,
    mock_plan_repository,
    mock_recipe_repository,
    mock_ingredient_repository,
    mock_settings_repository,
    local_auth_header,
    local_org_id,
    calendar_sync,
):
    mock_plan_repository.get.return_value = plan(first_day=date(2026, 12, 13), days=_three_days())
    _lockable(mock_recipe_repository, mock_ingredient_repository)
    _recipes(mock_recipe_repository, recipe(SOUP_ID, "Soppa"))
    mock_settings_repository.get.return_value = replace(DEFAULT_SETTINGS, default_servings=6)

    resp = client.put(DINNER_PATH, json={"recipeId": str(SOUP_ID)}, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    assert resp.json()["id"] == str(PLAN_ID)
    # A new PlanDayFields has no flag: the day is written whole, so its No suitable option goes in the same write.
    mock_plan_repository.save_days.assert_awaited_once_with(
        local_org_id, PLAN_ID, _placed(date(2026, 12, 15), SOUP_ID, "Soppa", 6)
    )
    calendar_sync.wake.assert_called_once_with(local_org_id)  # the day's calendar entry shows the new dinner


def test_set_dinner_takes_the_servings_of_the_days_more_servings_event(
    client,
    mock_plan_repository,
    mock_recipe_repository,
    mock_ingredient_repository,
    mock_event_repository,
    local_auth_header,
    local_org_id,
):
    mock_plan_repository.get.return_value = plan(first_day=date(2026, 12, 13), days=_three_days())
    _lockable(mock_recipe_repository, mock_ingredient_repository)
    _recipes(mock_recipe_repository, recipe(SOUP_ID, "Soppa"))
    mock_event_repository.list_between.return_value = [
        StoredEvent(id=uuid.uuid4(), day=date(2026, 12, 15), kind="moreServings", note=None, servings=8)
    ]

    resp = client.put(DINNER_PATH, json={"recipeId": str(SOUP_ID)}, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    mock_plan_repository.save_days.assert_awaited_once_with(
        local_org_id, PLAN_ID, _placed(date(2026, 12, 15), SOUP_ID, "Soppa", 8)
    )


@pytest.mark.parametrize(
    "event",
    [
        {"kind": "noDinner"},
        {"kind": "needLeftovers", "source_day": date(2026, 12, 14)},
        {"kind": "needLeftovers", "meal_ids": (uuid.uuid4(),)},
    ],
)
def test_set_dinner_on_a_no_dinner_or_leftovers_day_is_422(
    client, mock_plan_repository, mock_recipe_repository, mock_event_repository, local_auth_header, event
):
    mock_plan_repository.get.return_value = plan(first_day=date(2026, 12, 13), days=_three_days())
    mock_event_repository.list_between.return_value = [
        StoredEvent(id=uuid.uuid4(), day=date(2026, 12, 15), note=None, **event)
    ]

    resp = client.put(DINNER_PATH, json={"recipeId": str(SOUP_ID)}, headers=local_auth_header)

    assert resp.status_code == 422, resp.text
    assert "only through that event" in resp.json()["detail"]
    mock_recipe_repository.get_locked.assert_not_awaited()
    mock_plan_repository.save_days.assert_not_awaited()


def test_set_dinner_replaces_the_dinner_of_a_filled_day(
    client, mock_plan_repository, mock_recipe_repository, mock_ingredient_repository, local_auth_header, local_org_id
):
    mock_plan_repository.get.return_value = plan(first_day=date(2026, 12, 13), days=_three_days())
    _lockable(mock_recipe_repository, mock_ingredient_repository)
    _recipes(mock_recipe_repository, recipe(SOUP_ID, "Soppa"))

    resp = client.put(
        f"/api/v1/plans/{PLAN_ID}/days/2026-12-14/dinner", json={"recipeId": str(SOUP_ID)}, headers=local_auth_header
    )

    assert resp.status_code == 200, resp.text
    mock_plan_repository.save_days.assert_awaited_once_with(
        local_org_id,
        PLAN_ID,
        _placed(date(2026, 12, 14), SOUP_ID, "Soppa", DEFAULT_SETTINGS.default_servings),
    )


def test_set_dinner_to_the_recipe_the_day_has_changes_nothing(
    client, mock_plan_repository, mock_recipe_repository, mock_ingredient_repository, local_auth_header, calendar_sync
):
    mock_plan_repository.get.return_value = plan(first_day=date(2026, 12, 13), days=_three_days(side=BROCCOLI))
    _main_with_sides(mock_recipe_repository, BROCCOLI)
    _lockable(mock_recipe_repository, mock_ingredient_repository)

    resp = client.put(
        f"/api/v1/plans/{PLAN_ID}/days/2026-12-14/dinner", json={"recipeId": str(PORK_ID)}, headers=local_auth_header
    )

    assert resp.status_code == 200, resp.text
    assert resp.json()["days"][1]["dinner"]["sides"] == [
        {
            "kind": "ingredient",
            "ingredientId": str(BROCCOLI_ID),
            "always": False,
            "amount": None,
            "leftovers": False,
            "needsCooking": False,
            "canBeLeftovers": False,
        }
    ]
    mock_plan_repository.save_days.assert_not_awaited()
    calendar_sync.wake.assert_not_called()


def test_set_dinner_picks_a_side_that_reuses_what_the_other_days_need(
    client, mock_plan_repository, mock_recipe_repository, mock_ingredient_repository, local_auth_header
):
    # Monday's Fläskfilé has broccoli as its side, so the soup's broccoli side wins over rice and coleslaw.
    mock_plan_repository.get.return_value = plan(first_day=date(2026, 12, 13), days=_three_days(side=BROCCOLI))
    _lockable(mock_recipe_repository, mock_ingredient_repository)
    _recipes(
        mock_recipe_repository,
        replace(
            recipe(SOUP_ID, "Soppa"),
            sides=_main_sides([IngredientSideFields(ingredient_id=RICE_ID), COLESLAW, BROCCOLI]),
        ),
    )

    resp = client.put(DINNER_PATH, json={"recipeId": str(SOUP_ID)}, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    [placed] = mock_plan_repository.save_days.await_args.args[2]
    assert placed.dinner.sides == (BROCCOLI,)


def test_set_dinner_locks_the_plans_then_the_recipe_then_the_side_before_writing(
    client, mock_plan_repository, mock_recipe_repository, mock_ingredient_repository, local_auth_header, local_org_id
):
    mock_plan_repository.get.return_value = plan(first_day=date(2026, 12, 13), days=_three_days())
    _lockable(mock_recipe_repository, mock_ingredient_repository)
    _recipes(mock_recipe_repository, replace(recipe(SOUP_ID, "Soppa"), sides=(MainSide(COLESLAW),)))
    calls = MagicMock()
    calls.attach_mock(mock_plan_repository.lock_plans, "lock_plans")
    calls.attach_mock(mock_recipe_repository.get_locked, "get_locked")
    calls.attach_mock(mock_plan_repository.save_days, "save_days")

    resp = client.put(DINNER_PATH, json={"recipeId": str(SOUP_ID)}, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    assert calls.mock_calls == [
        call.lock_plans(local_org_id),  # the one that reads what was bought first (#80)
        call.lock_plans(local_org_id),
        call.get_locked(local_org_id, SOUP_ID, for_change=False),
        call.get_locked(local_org_id, COLESLAW_ID, for_change=False),
        call.save_days(local_org_id, PLAN_ID, _placed(date(2026, 12, 15), SOUP_ID, "Soppa", 4, side=COLESLAW)),
    ]


def test_set_dinner_goes_without_a_side_that_was_deleted_meanwhile(
    client, mock_plan_repository, mock_recipe_repository, mock_ingredient_repository, local_auth_header
):
    mock_plan_repository.get.return_value = plan(first_day=date(2026, 12, 13), days=_three_days())
    mock_recipe_repository.get_locked.side_effect = lambda household_id, recipe_id, for_change: (
        locked(recipe_id) if recipe_id == SOUP_ID else None
    )
    _recipes(mock_recipe_repository, replace(recipe(SOUP_ID, "Soppa"), sides=(MainSide(COLESLAW),)))

    resp = client.put(DINNER_PATH, json={"recipeId": str(SOUP_ID)}, headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    [placed] = mock_plan_repository.save_days.await_args.args[2]
    assert placed.dinner.sides == ()


@pytest.mark.parametrize("recipe_id", [COLESLAW_ID, uuid.UUID("00000000-0000-4000-8000-0000000000ff")])
def test_set_dinner_with_a_side_or_unknown_recipe_is_422(
    client, mock_plan_repository, mock_recipe_repository, local_auth_header, recipe_id
):
    mock_plan_repository.get.return_value = plan(first_day=date(2026, 12, 13), days=_three_days())
    mock_recipe_repository.get_locked.side_effect = lambda household_id, recipe_id, for_change: (
        locked(recipe_id, is_side=True) if recipe_id == COLESLAW_ID else None
    )

    resp = client.put(DINNER_PATH, json={"recipeId": str(recipe_id)}, headers=local_auth_header)

    assert resp.status_code == 422, resp.text
    assert resp.json()["detail"] == "recipeId is not one of the household's main recipes."
    mock_plan_repository.save_days.assert_not_awaited()


def test_set_dinner_on_a_day_before_today_is_422(client, mock_plan_repository, local_auth_header):
    mock_plan_repository.get.return_value = plan(first_day=date(2026, 12, 13), days=_three_days())

    resp = client.put(
        f"/api/v1/plans/{PLAN_ID}/days/2026-12-13/dinner", json={"recipeId": str(SOUP_ID)}, headers=local_auth_header
    )

    assert resp.status_code == 422, resp.text
    assert "before today" in resp.json()["detail"]
    mock_plan_repository.save_days.assert_not_awaited()


def test_set_dinner_on_an_unknown_plan_or_a_date_outside_it_is_404(client, mock_plan_repository, local_auth_header):
    body = {"recipeId": str(SOUP_ID)}
    assert client.put(DINNER_PATH, json=body, headers=local_auth_header).status_code == 404
    mock_plan_repository.get.return_value = plan()
    resp = client.put(f"/api/v1/plans/{PLAN_ID}/days/2026-12-16/dinner", json=body, headers=local_auth_header)
    assert resp.status_code == 404, resp.text
    mock_plan_repository.save_days.assert_not_awaited()


@pytest.mark.parametrize(
    ("path", "body"),
    [
        (DINNER_PATH, {}),
        (DINNER_PATH, {"recipeId": "soppa"}),
        (DINNER_PATH, {"recipeId": None}),
        (f"/api/v1/plans/{PLAN_ID}/days/15-12-2026/dinner", {"recipeId": str(SOUP_ID)}),
        ("/api/v1/plans/nope/days/2026-12-15/dinner", {"recipeId": str(SOUP_ID)}),
    ],
)
def test_set_dinner_with_a_malformed_request_is_422(client, mock_plan_repository, local_auth_header, path, body):
    resp = client.put(path, json=body, headers=local_auth_header)

    assert resp.status_code == 422, resp.text
    mock_plan_repository.lock_plans.assert_not_awaited()


# ───────── Freezer packs (#68) ─────────


FILET_ID = uuid.UUID("00000000-0000-4000-8000-0000000000a1")
PEAS_ID = uuid.UUID("00000000-0000-4000-8000-0000000000a2")
PACK_ID = uuid.UUID("00000000-0000-4000-8000-0000000000b1")
PEAS_PACK_ID = uuid.UUID("00000000-0000-4000-8000-0000000000b2")


def _frozen(ingredient_id, mode):
    return StoredIngredient(
        id=ingredient_id,
        name="Fryst",
        store_category_id=uuid.uuid4(),
        base_unit="g",
        fresh=False,
        can_be_frozen=True,
        freezer_mode=mode,
        thaw_days_ahead=1,
        is_protein=False,
        protein_family_id=None,
    )


def _pack(pack_id, ingredient_id, size):
    return StoredFreezerPack(id=pack_id, ingredient_id=ingredient_id, size=size, added_on=date(2026, 12, 1))


def _freezer_recipe(recipe_id, name, ingredient_id, amount, *, is_side=False, servings=4, sides=()):
    return replace(
        recipe(recipe_id, name),
        lines=(RecipeLineFields(ingredient_id=ingredient_id, amount=Decimal(amount)),),
        favourite=False,
        is_side=is_side,
        servings=servings,
        sides=tuple(sides),
    )


def _cooks(day, recipe_id, name="Fläskfilé", *, servings=4, side=None):
    return PlanDayFields(
        day=day,
        dinner=PlanDinnerFields(recipe_id=recipe_id, recipe_name=name, servings=servings, sides=_one(side)),
    )


def _packs_of(body, plan_key, day):
    [found] = [d for d in body[plan_key]["days"] if d["date"] == day]
    return [(pack["packId"], pack["amount"]) for pack in found["dinner"]["packs"]]


def test_a_draft_overlapping_the_active_plan_claims_before_the_days_it_replaces(
    client,
    mock_plan_repository,
    mock_recipe_repository,
    mock_ingredient_repository,
    mock_freezer_pack_repository,
    local_auth_header,
):
    mock_freezer_pack_repository.list_for_household.return_value = [_pack(PACK_ID, FILET_ID, 600)]
    mock_ingredient_repository.list_for_household.return_value = [_frozen(FILET_ID, "wholePack")]
    mock_recipe_repository.list_for_household.return_value = [_freezer_recipe(PORK_ID, "Fläskfilé", FILET_ID, 600)]
    # The active plan has the 15th and the 16th, the draft starts on the 15th: the draft replaces the 15th.
    active = plan(
        plan_id=OTHER_PLAN_ID,
        status="active",
        first_day=date(2026, 12, 15),
        last_day=date(2026, 12, 16),
        days=[_cooks(date(2026, 12, 15), PORK_ID), _cooks(date(2026, 12, 16), PORK_ID)],
    )
    draft = plan(
        first_day=date(2026, 12, 15),
        last_day=date(2026, 12, 15),
        days=[_cooks(date(2026, 12, 15), PORK_ID)],
    )
    mock_plan_repository.find_current.side_effect = find_current(active=active, draft=draft)

    body = client.get("/api/v1/plans/current", headers=local_auth_header).json()

    assert _packs_of(body, "draft", "2026-12-15") == [(str(PACK_ID), 600)]
    # The active plan's own 15th is replaced by the draft's, and its 16th has no pack left.
    assert _packs_of(body, "active", "2026-12-15") == []
    assert _packs_of(body, "active", "2026-12-16") == []


def test_the_active_plans_days_after_the_drafts_period_keep_claiming(
    client,
    mock_plan_repository,
    mock_recipe_repository,
    mock_ingredient_repository,
    mock_freezer_pack_repository,
    local_auth_header,
):
    mock_freezer_pack_repository.list_for_household.return_value = [_pack(PACK_ID, FILET_ID, 600)]
    mock_ingredient_repository.list_for_household.return_value = [_frozen(FILET_ID, "wholePack")]
    mock_recipe_repository.list_for_household.return_value = [_freezer_recipe(PORK_ID, "Fläskfilé", FILET_ID, 600)]
    active = plan(
        plan_id=OTHER_PLAN_ID,
        status="active",
        first_day=date(2026, 12, 14),
        last_day=date(2026, 12, 14),
        days=[_cooks(date(2026, 12, 14), PORK_ID)],
    )
    draft = plan(first_day=date(2026, 12, 15), last_day=date(2026, 12, 15), days=[_cooks(date(2026, 12, 15), PORK_ID)])
    mock_plan_repository.find_current.side_effect = find_current(active=active, draft=draft)

    body = client.get("/api/v1/plans/current", headers=local_auth_header).json()

    assert _packs_of(body, "active", "2026-12-14") == [(str(PACK_ID), 600)]
    assert _packs_of(body, "draft", "2026-12-15") == []


def test_a_side_recipe_claims_its_packs_and_a_plain_ingredient_side_claims_none(
    client,
    mock_plan_repository,
    mock_recipe_repository,
    mock_ingredient_repository,
    mock_freezer_pack_repository,
    local_auth_header,
):
    side_id = uuid.UUID("00000000-0000-4000-8000-0000000000c1")
    mock_freezer_pack_repository.list_for_household.return_value = [
        _pack(PACK_ID, FILET_ID, 600),
        _pack(PEAS_PACK_ID, PEAS_ID, 1000),
    ]
    mock_ingredient_repository.list_for_household.return_value = [
        _frozen(FILET_ID, "wholePack"),
        _frozen(PEAS_ID, "loose"),
    ]
    mock_recipe_repository.list_for_household.return_value = [
        _freezer_recipe(
            PORK_ID,
            "Fläskfilé",
            FILET_ID,
            600,
            sides=_main_sides([RecipeSideFields(recipe_id=side_id), IngredientSideFields(ingredient_id=PEAS_ID)]),
        ),
        # 200 g of peas for 2 servings: 400 g at the dinner's 4.
        _freezer_recipe(side_id, "Ärtsallad", PEAS_ID, 200, is_side=True, servings=2),
    ]
    with_recipe_side = plan(
        days=[_cooks(date(2026, 12, 14), PORK_ID, side=RecipeSideFields(recipe_id=side_id))],
        first_day=date(2026, 12, 14),
        last_day=date(2026, 12, 14),
    )
    mock_plan_repository.find_current.side_effect = find_current(draft=with_recipe_side)

    body = client.get("/api/v1/plans/current", headers=local_auth_header).json()

    assert _packs_of(body, "draft", "2026-12-14") == [(str(PACK_ID), 600), (str(PEAS_PACK_ID), 400)]

    with_ingredient_side = plan(
        days=[_cooks(date(2026, 12, 14), PORK_ID, side=IngredientSideFields(ingredient_id=PEAS_ID))],
        first_day=date(2026, 12, 14),
        last_day=date(2026, 12, 14),
    )
    mock_plan_repository.find_current.side_effect = find_current(draft=with_ingredient_side)

    body = client.get("/api/v1/plans/current", headers=local_auth_header).json()

    assert _packs_of(body, "draft", "2026-12-14") == [(str(PACK_ID), 600)]


def test_a_cooking_day_claims_for_the_leftovers_days_eating_from_it(
    client,
    mock_plan_repository,
    mock_recipe_repository,
    mock_ingredient_repository,
    mock_freezer_pack_repository,
    mock_event_repository,
    local_auth_header,
):
    mock_freezer_pack_repository.list_for_household.return_value = [
        _pack(PACK_ID, FILET_ID, 600),
        _pack(PEAS_PACK_ID, FILET_ID, 1200),
    ]
    mock_ingredient_repository.list_for_household.return_value = [_frozen(FILET_ID, "wholePack")]
    mock_recipe_repository.list_for_household.return_value = [_freezer_recipe(PORK_ID, "Fläskfilé", FILET_ID, 600)]
    leftovers = PlanDayFields(day=date(2026, 12, 15), dinner=None, leftovers_servings=4)
    mock_plan_repository.find_current.side_effect = find_current(
        draft=plan(
            days=[_cooks(date(2026, 12, 14), PORK_ID), leftovers],
            first_day=date(2026, 12, 14),
            last_day=date(2026, 12, 15),
        )
    )
    mock_event_repository.list_between.return_value = [
        StoredEvent(
            id=uuid.uuid4(), day=date(2026, 12, 15), kind="needLeftovers", note=None, source_day=date(2026, 12, 14)
        )
    ]

    body = client.get("/api/v1/plans/current", headers=local_auth_header).json()

    # 8 servings need 1 200 g: the large pack, not the small one.
    assert _packs_of(body, "draft", "2026-12-14") == [(str(PEAS_PACK_ID), 1200)]
    assert body["draft"]["days"][1]["dinner"]["packs"] == []
