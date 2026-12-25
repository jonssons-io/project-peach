"""The event endpoints through the router, with real auth and mocked repositories. Today is 14 December 2026."""

import uuid
from dataclasses import replace
from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock, call

import pytest

from app.repositories.protocols import (
    DaySide,
    EventFields,
    EventMeal,
    IngredientSideFields,
    LimitedTimeReason,
    MainSide,
    PlanDayFields,
    PlanDinnerFields,
    StoredEvent,
    StoredPlan,
)
from tests.unit.routers.test_plans_router import recipe

EVENT_ID = uuid.UUID("3c9e2a7d-5b1f-4d8e-a2c6-9f0b7e1d4a58")
MEAL_ID = uuid.UUID("7b2e4c1a-9d3f-4e8b-a6c5-2f1d0e9b8a73")
OTHER_MEAL_ID = uuid.UUID("1a2b3c4d-5e6f-4a8b-9c0d-1e2f3a4b5c6d")
RECIPE_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")
BROCCOLI_ID = uuid.UUID("00000000-0000-4000-8000-0000000000a1")
TODAY = date(2026, 12, 14)
DAY = date(2026, 12, 16)


def stored(day=DAY, kind="noDinner", *, event_id=None, **fields) -> StoredEvent:
    return StoredEvent(id=event_id or uuid.uuid4(), day=day, kind=kind, note=fields.pop("note", None), **fields)


def body(day=DAY, kind="noDinner", note=None, **fields) -> dict:
    return {"date": day.isoformat(), "kind": kind, "note": note} | fields


@pytest.fixture
def saved(mock_event_repository):
    """create and update answer with what they were given."""

    async def save(household_id, *args):
        fields: EventFields = args[-1]
        return StoredEvent(
            id=EVENT_ID,
            day=fields.day,
            kind=fields.kind,
            note=fields.note,
            servings=fields.servings,
            max_minutes=fields.max_minutes,
            tag=fields.tag,
            source_day=fields.source_day,
            meal_ids=fields.meal_ids,
        )

    mock_event_repository.create = AsyncMock(side_effect=save)
    mock_event_repository.update = AsyncMock(side_effect=save)
    return mock_event_repository


def test_create_saves_the_event_trimmed_and_answers_201(client, local_auth_header, local_org_id, saved, calendar_sync):
    resp = client.post(
        "/api/v1/events", headers=local_auth_header, json=body(kind="moreServings", note="  Mormor  ", servings=8)
    )

    assert resp.status_code == 201, resp.text
    assert resp.json() == {
        **body(kind="moreServings", note="Mormor", servings=8),
        "id": str(EVENT_ID),
        "unusedBought": None,
    }
    assert saved.create.await_args == call(
        local_org_id, EventFields(day=DAY, kind="moreServings", note="Mormor", servings=8)
    )
    calendar_sync.wake.assert_called_once_with(local_org_id)  # the day's dinner may change


@pytest.mark.parametrize(
    ("event", "fields"),
    [
        (body(kind="limitedTime", maxMinutes=20), {"max_minutes": 20}),
        (body(kind="needLeftovers", source={"from": "day", "date": "2026-12-15"}), {"source_day": date(2026, 12, 15)}),
        (
            body(kind="needLeftovers", source={"from": "freezer", "mealIds": [str(MEAL_ID)]}),
            {"meal_ids": (MEAL_ID,)},
        ),
        (body(kind="noDinner", note="   "), {}),
    ],
)
def test_each_kind_is_stored_with_its_own_field(
    client, local_auth_header, local_org_id, saved, mock_freezer_meal_repository, event, fields
):
    mock_freezer_meal_repository.lock_for_reserving = AsyncMock(return_value={MEAL_ID})

    resp = client.post("/api/v1/events", headers=local_auth_header, json=event)

    assert resp.status_code == 201, resp.text
    assert resp.json() == {**event, "note": None, "id": str(EVENT_ID), "unusedBought": None}
    assert saved.create.await_args == call(local_org_id, EventFields(day=DAY, kind=event["kind"], note=None, **fields))


def test_a_special_tag_must_be_on_a_recipe(client, local_auth_header, local_org_id, saved, mock_recipe_repository):
    resp = client.post("/api/v1/events", headers=local_auth_header, json=body(kind="special", tag=" Fest "))
    assert resp.status_code == 422
    assert mock_recipe_repository.has_special_tag.await_args == call(local_org_id, "Fest")

    mock_recipe_repository.has_special_tag = AsyncMock(return_value=True)
    resp = client.post("/api/v1/events", headers=local_auth_header, json=body(kind="special", tag=" Fest "))
    assert resp.status_code == 201, resp.text
    assert resp.json()["tag"] == "Fest"


@pytest.mark.parametrize(
    "event",
    [
        body(day=date(2026, 12, 13)),
        body(kind="moreServings", servings=0),
        body(kind="limitedTime", maxMinutes=601),
        body(note="x" * 61),
        body(kind="needLeftovers", source={"from": "day", "date": "2026-12-13"}),
        body(kind="needLeftovers", source={"from": "day", "date": "2026-12-16"}),
        body(day=date(2026, 12, 18), kind="needLeftovers", source={"from": "day", "date": "2026-12-15"}),
        body(kind="needLeftovers", source={"from": "freezer", "mealIds": []}),
        body(kind="needLeftovers", source={"from": "freezer", "mealIds": [str(MEAL_ID), str(MEAL_ID)]}),
        body(kind="needLeftovers", source={"from": "freezer", "mealIds": [str(OTHER_MEAL_ID)]}),
        {"date": 1797033600, "kind": "noDinner", "note": None},
    ],
)
def test_invalid_events_are_422_and_nothing_is_saved(
    client, local_auth_header, saved, mock_freezer_meal_repository, event
):
    mock_freezer_meal_repository.lock_for_reserving = AsyncMock(return_value={MEAL_ID})

    resp = client.post("/api/v1/events", headers=local_auth_header, json=event)

    assert resp.status_code == 422, resp.text
    saved.create.assert_not_awaited()


@pytest.mark.parametrize(
    ("existing", "event", "code"),
    [
        ([stored(kind="moreServings", servings=4)], body(kind="moreServings", servings=8), "eventKindTaken"),
        ([stored(kind="special", tag="Fest")], body(kind="noDinner"), "eventKindsClash"),
        ([stored(kind="noDinner")], body(kind="limitedTime", maxMinutes=20), "eventKindsClash"),
        (
            [stored(kind="limitedTime", max_minutes=20)],
            body(kind="needLeftovers", source={"from": "day", "date": "2026-12-15"}),
            "eventKindsClash",
        ),
        (
            [stored(kind="needLeftovers", meal_ids=(OTHER_MEAL_ID,))],
            body(kind="moreServings", servings=6),
            "eventKindsClash",
        ),
        (
            [stored(kind="moreServings", servings=6)],
            body(kind="needLeftovers", source={"from": "freezer", "mealIds": [str(MEAL_ID)]}),
            "eventKindsClash",
        ),
        ([stored(day=date(2026, 12, 18), kind="needLeftovers", source_day=DAY)], body(), "leftoversSourceInUse"),
        (
            [stored(day=date(2026, 12, 15), kind="noDinner")],
            body(kind="needLeftovers", source={"from": "day", "date": "2026-12-15"}),
            "leftoversSourceNotCooking",
        ),
    ],
)
def test_a_day_that_cant_take_the_event_is_409_with_its_code(
    client, local_auth_header, saved, mock_freezer_meal_repository, existing, event, code
):
    mock_freezer_meal_repository.lock_for_reserving = AsyncMock(return_value={MEAL_ID})
    saved.list_between = AsyncMock(return_value=existing)

    resp = client.post("/api/v1/events", headers=local_auth_header, json=event)

    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == code
    saved.create.assert_not_awaited()


def test_a_meal_reserved_by_another_event_is_409(client, local_auth_header, saved, mock_freezer_meal_repository):
    mock_freezer_meal_repository.lock_for_reserving = AsyncMock(return_value={MEAL_ID})
    saved.reserved = AsyncMock(return_value={MEAL_ID: stored(day=date(2026, 12, 20), kind="needLeftovers")})
    event = body(kind="needLeftovers", source={"from": "freezer", "mealIds": [str(MEAL_ID)]})

    resp = client.post("/api/v1/events", headers=local_auth_header, json=event)

    assert resp.status_code == 409
    assert resp.json()["code"] == "mealReserved"


def test_a_change_is_checked_without_the_event_itself(client, local_auth_header, local_org_id, saved, calendar_sync):
    current = stored(kind="moreServings", event_id=EVENT_ID, servings=4)
    saved.get = AsyncMock(return_value=current)
    saved.list_between = AsyncMock(return_value=[current])

    resp = client.put(
        f"/api/v1/events/{EVENT_ID}", headers=local_auth_header, json=body(kind="moreServings", servings=8)
    )

    assert resp.status_code == 200, resp.text
    assert saved.update.await_args == call(
        local_org_id, EVENT_ID, EventFields(day=DAY, kind="moreServings", note=None, servings=8)
    )
    calendar_sync.wake.assert_called_once_with(local_org_id)


@pytest.mark.parametrize("method", ["PUT", "DELETE"])
def test_an_event_before_today_cant_change(client, local_auth_header, saved, method, calendar_sync):
    saved.get = AsyncMock(return_value=stored(day=date(2026, 12, 13), event_id=EVENT_ID))

    resp = client.request(method, f"/api/v1/events/{EVENT_ID}", headers=local_auth_header, json=body())

    assert resp.status_code == 422
    saved.update.assert_not_awaited()
    saved.delete.assert_not_awaited()
    calendar_sync.wake.assert_not_called()


@pytest.mark.parametrize("method", ["PUT", "DELETE"])
def test_an_unknown_event_is_404(client, local_auth_header, method):
    resp = client.request(method, f"/api/v1/events/{EVENT_ID}", headers=local_auth_header, json=body())

    assert resp.status_code == 404


def test_delete_answers_200_with_no_warning_yet(client, local_auth_header, local_org_id, saved, calendar_sync):
    saved.get = AsyncMock(return_value=stored(event_id=EVENT_ID))
    saved.delete = AsyncMock(return_value=True)

    resp = client.delete(f"/api/v1/events/{EVENT_ID}", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == {"unusedBought": None}
    assert saved.delete.await_args == call(local_org_id, EVENT_ID)
    calendar_sync.wake.assert_called_once_with(local_org_id)


def test_list_answers_the_events_in_the_period(client, local_auth_header, local_org_id, mock_event_repository):
    events = [
        stored(kind="needLeftovers", event_id=EVENT_ID, meal_ids=(MEAL_ID,)),
        stored(day=date(2026, 12, 17), kind="special", event_id=EVENT_ID, tag="Fest", note="Jul"),
    ]
    mock_event_repository.list_between = AsyncMock(return_value=events)

    resp = client.get("/api/v1/events?from=2026-12-14&to=2026-12-27", headers=local_auth_header)

    assert resp.status_code == 200
    assert resp.json() == [
        {
            "id": str(EVENT_ID),
            "date": "2026-12-16",
            "kind": "needLeftovers",
            "note": None,
            "source": {"from": "freezer", "mealIds": [str(MEAL_ID)]},
        },
        {"id": str(EVENT_ID), "date": "2026-12-17", "kind": "special", "note": "Jul", "tag": "Fest"},
    ]
    assert mock_event_repository.list_between.await_args == call(local_org_id, TODAY, date(2026, 12, 27))


@pytest.mark.parametrize(
    "query", ["from=2026-12-27&to=2026-12-14", "from=2026-01-01&to=2027-01-02", "from=2026-12-14", "from=x&to=y"]
)
def test_list_refuses_a_bad_period(client, local_auth_header, query):
    assert client.get(f"/api/v1/events?{query}", headers=local_auth_header).status_code == 422


# ───────── The plans follow the events ─────────


def _plan(days) -> StoredPlan:
    return StoredPlan(id=uuid.uuid4(), status="draft", first_day=days[0].day, last_day=days[-1].day, days=tuple(days))


def test_a_change_proposes_the_old_and_new_days_again_in_the_plans_that_have_them(
    client, local_auth_header, local_org_id, saved, mock_plan_repository
):
    plan = _plan([PlanDayFields(day=date(2026, 12, 14 + offset), dinner=None) for offset in range(7)])
    mock_plan_repository.find_current = AsyncMock(
        side_effect=lambda _household_id, status, _today: plan if status == "draft" else None
    )
    current = stored(day=date(2026, 12, 15), kind="moreServings", event_id=EVENT_ID, servings=4)
    saved.get = AsyncMock(return_value=current)

    resp = client.put(f"/api/v1/events/{EVENT_ID}", headers=local_auth_header, json=body(kind="noDinner"))

    assert resp.status_code == 200, resp.text
    (household_id, plan_id, days), _ = mock_plan_repository.save_days.await_args
    assert (household_id, plan_id) == (local_org_id, plan.id)
    assert [day.day for day in days] == [date(2026, 12, 15), DAY]


def test_a_note_only_change_proposes_nothing(client, local_auth_header, saved, mock_plan_repository):
    saved.get = AsyncMock(return_value=stored(event_id=EVENT_ID, note="Bio"))

    resp = client.put(f"/api/v1/events/{EVENT_ID}", headers=local_auth_header, json=body(note="Teater"))

    assert resp.status_code == 200, resp.text
    # The plans are read to compare what is bought before and after (#80), but nothing is proposed or written.
    mock_plan_repository.save_days.assert_not_awaited()


def test_the_plan_reads_leftovers_and_freezer_days_from_the_events(
    client, local_auth_header, mock_plan_repository, mock_event_repository, mock_recipe_repository
):
    broccoli = MainSide(IngredientSideFields(ingredient_id=BROCCOLI_ID), amount=Decimal(400))
    mock_recipe_repository.list_for_household.return_value = [replace(recipe(RECIPE_ID, "Gryta"), sides=(broccoli,))]
    mon, tue, wed, thu, fri = (date(2026, 12, 14 + offset) for offset in range(5))
    plan = _plan(
        [
            PlanDayFields(
                day=mon,
                dinner=PlanDinnerFields(
                    recipe_id=RECIPE_ID,
                    recipe_name="Gryta",
                    servings=6,
                    sides=(IngredientSideFields(ingredient_id=BROCCOLI_ID),),
                ),
            ),
            # A flag left on a day that no longer cooks isn't shown.
            PlanDayFields(
                day=tue,
                dinner=None,
                leftovers_servings=2,
                no_suitable_option=(LimitedTimeReason(max_minutes=5),),
                sides=(DaySide(broccoli.side, leftovers=True),),
                sides_recipe_id=RECIPE_ID,
            ),
            PlanDayFields(
                day=wed, dinner=None, leftovers_servings=4, sides=(DaySide(broccoli.side),), sides_recipe_id=RECIPE_ID
            ),
            PlanDayFields(day=thu, dinner=None),
            PlanDayFields(day=fri, dinner=None),
        ]
    )
    mock_plan_repository.find_current = AsyncMock(side_effect=[None, plan])
    meal = EventMeal(id=MEAL_ID, recipe_id=RECIPE_ID, recipe_name="Lasagne", servings=3)
    mock_event_repository.list_between = AsyncMock(
        return_value=[
            stored(day=tue, kind="needLeftovers", source_day=mon),
            stored(day=wed, kind="needLeftovers", source_day=mon),
            stored(day=thu, kind="needLeftovers", meal_ids=(MEAL_ID,), meals=(meal,)),
            stored(day=fri, kind="needLeftovers", meal_ids=()),
        ]
    )

    resp = client.get("/api/v1/plans/current", headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    days = resp.json()["draft"]["days"]
    assert [day["noSuitableOption"] for day in days] == [None] * 5
    dinners = [day["dinner"] for day in days]
    # Each leftovers day shows its own sides, with what its servings are of them (400 g with 4 servings of the stew):
    # Tuesday eats the broccoli as leftovers, so Monday makes it for 6 + 2, and Wednesday makes its own. The freezer
    # day's sides aren't picked yet.
    side = {"kind": "ingredient", "ingredientId": str(BROCCOLI_ID)}
    leftovers = {
        "recipeId": str(RECIPE_ID),
        "recipeName": "Gryta",
        "side": side,
        "leftoversOf": "2026-12-14",
        "fromFreezer": [],
        "packs": [],
        "extra": None,
    }
    assert dinners == [
        {
            "recipeId": str(RECIPE_ID),
            "recipeName": "Gryta",
            "servings": 12,
            "side": side,
            "sides": [{**side, "always": False, "amount": 800.0, "leftovers": False}],
            "leftoversOf": None,
            "fromFreezer": [],
            "packs": [],
            "extra": None,
        },
        {**leftovers, "servings": 2, "sides": [{**side, "always": False, "amount": 200.0, "leftovers": True}]},
        {**leftovers, "servings": 4, "sides": [{**side, "always": False, "amount": 400.0, "leftovers": False}]},
        {
            "recipeId": str(RECIPE_ID),
            "recipeName": "Lasagne",
            "servings": 3,
            "side": None,
            "sides": [],
            "leftoversOf": None,
            "fromFreezer": [
                {"mealId": str(MEAL_ID), "recipeId": str(RECIPE_ID), "recipeName": "Lasagne", "servings": 3}
            ],
            "packs": [],
            "extra": None,
        },
        None,
    ]


MEAL = EventMeal(id=MEAL_ID, recipe_id=RECIPE_ID, recipe_name="Gryta", servings=3)


@pytest.mark.parametrize("source", [{"source_day": TODAY}, {"meal_ids": (MEAL_ID,), "meals": (MEAL,)}])
def test_the_old_side_of_a_leftovers_or_freezer_day_cant_be_changed(
    client, local_auth_header, mock_plan_repository, mock_event_repository, source
):
    plan = _plan(
        [
            PlanDayFields(day=TODAY, dinner=PlanDinnerFields(recipe_id=RECIPE_ID, recipe_name="Gryta", servings=4)),
            PlanDayFields(day=date(2026, 12, 15), dinner=None, leftovers_servings=4),
        ]
    )
    mock_plan_repository.get = AsyncMock(return_value=plan)
    mock_event_repository.list_between = AsyncMock(
        return_value=[stored(day=date(2026, 12, 15), kind="needLeftovers", **source)]
    )

    resp = client.put(f"/api/v1/plans/{plan.id}/days/2026-12-15/side", headers=local_auth_header, json={"side": None})

    assert resp.status_code == 422
    assert "leftovers" in resp.json()["detail"]
    mock_plan_repository.set_sides.assert_not_awaited()
