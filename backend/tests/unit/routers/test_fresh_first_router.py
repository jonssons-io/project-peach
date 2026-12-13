"""Fresh-first ordering (#23) through the router: the picker's order and re-roll's pick, with real auth and mocked
repositories. Today is Monday 14 December 2026, the day the plan starts, so the big shop is today and a day's
distance from shopping is its distance from today (the weekly shop is Saturday 19 December)."""

import uuid
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from app.config import settings as app_settings
from app.generated.models import BaseUnit
from app.repositories.protocols import PlanDayFields, RecipeLineFields, StoredIngredient
from tests.unit.routers.test_plans_router import PLAN_ID, locked, plan, recipe, save_draft  # noqa: F401 (a fixture)

MON, TUE, WED, FRI = date(2026, 12, 14), date(2026, 12, 15), date(2026, 12, 16), date(2026, 12, 18)
SPINACH_ID = uuid.UUID("00000000-0000-4000-8000-0000000000e1")
RICE_ID = uuid.UUID("00000000-0000-4000-8000-0000000000e2")
STEW_ID = uuid.UUID("00000000-0000-4000-8000-0000000000a1")
PASTA_ID = uuid.UUID("00000000-0000-4000-8000-0000000000a2")
TACOS_ID = uuid.UUID("00000000-0000-4000-8000-0000000000a3")


def _candidates_path(day: date) -> str:
    return f"/api/v1/plans/{PLAN_ID}/days/{day.isoformat()}/candidates"


def _reroll_path(day: date) -> str:
    return f"/api/v1/plans/{PLAN_ID}/days/{day.isoformat()}/reroll"


def _with_line(stored, ingredient_id):
    return replace(stored, lines=(RecipeLineFields(ingredient_id=ingredient_id, amount=Decimal("1")),))


def _ingredient(ingredient_id, *, fresh):
    return StoredIngredient(
        id=ingredient_id,
        name="Ingrediens",
        store_category_id=uuid.uuid4(),
        base_unit=BaseUnit.G,
        fresh=fresh,
        can_be_frozen=False,
        freezer_mode=None,
        thaw_days_ahead=None,
        is_protein=False,
        protein_family_id=None,
    )


@pytest.fixture
def household(mock_plan_repository, mock_recipe_repository, mock_ingredient_repository):
    """Gryta uses spinach (fresh); Pasta and Tacos use rice (dry). By name they list Gryta, Pasta, Tacos, so a day
    that prefers dry recipes shows the order changing, and a day that prefers fresh ones keeps Gryta first."""
    mock_plan_repository.get.return_value = plan(
        first_day=MON, last_day=FRI, days=tuple(PlanDayFields(day=day, dinner=None) for day in (MON, TUE, WED, FRI))
    )
    mock_plan_repository.cooking_days_around.return_value = []
    stored = [
        _with_line(recipe(STEW_ID, "Gryta"), SPINACH_ID),
        _with_line(recipe(PASTA_ID, "Pasta"), RICE_ID),
        _with_line(recipe(TACOS_ID, "Tacos"), RICE_ID),
    ]
    mock_recipe_repository.list_for_household.return_value = stored
    mock_recipe_repository.get_locked.side_effect = lambda household_id, recipe_id, for_change: locked(recipe_id)
    mock_recipe_repository.get.side_effect = lambda household_id, recipe_id: next(
        (r for r in stored if r.id == recipe_id), None
    )
    mock_ingredient_repository.list_for_household.return_value = [
        _ingredient(SPINACH_ID, fresh=True),
        _ingredient(RICE_ID, fresh=False),
    ]
    mock_ingredient_repository.get_locked.return_value = object()
    mock_ingredient_repository.protein_families.return_value = {}


@pytest.fixture
def windows(monkeypatch):
    """Set the configured windows: early up to `early` days after shopping, late from `late`."""

    def _set(early: int, late: int) -> None:
        monkeypatch.setattr(app_settings, "fresh_early_max_days", early)
        monkeypatch.setattr(app_settings, "fresh_late_min_days", late)

    return _set


def _ids(resp):
    return [item["recipeId"] for item in resp.json()]


@pytest.mark.usefixtures("household")
def test_by_default_the_picker_lists_recipes_with_fresh_ingredients_before_the_others_on_every_day(
    client, local_auth_header
):
    for day in (MON, TUE, FRI):
        resp = client.get(_candidates_path(day), headers=local_auth_header)

        assert resp.status_code == 200, resp.text
        assert _ids(resp) == [str(STEW_ID), str(PASTA_ID), str(TACOS_ID)]


@pytest.mark.usefixtures("household")
def test_late_in_the_week_the_picker_lists_recipes_without_fresh_ingredients_first_and_never_hides_any(
    client, local_auth_header, windows
):
    windows(early=1, late=3)

    early = client.get(_candidates_path(TUE), headers=local_auth_header)  # 1 day after the big shop
    late = client.get(_candidates_path(FRI), headers=local_auth_header)  # 4 days after

    assert _ids(early) == [str(STEW_ID), str(PASTA_ID), str(TACOS_ID)]
    assert _ids(late) == [str(PASTA_ID), str(TACOS_ID), str(STEW_ID)]
    assert all(item["brokenRules"] == [] for item in late.json())


@pytest.mark.usefixtures("household")
def test_a_broken_rule_outranks_freshness_in_the_picker(client, mock_plan_repository, local_auth_header, windows):
    windows(early=1, late=3)
    # Pasta is planned the day before Friday, within the 14-day recipe gap: on a day that prefers dry recipes it still
    # comes after the two that break nothing.
    mock_plan_repository.cooking_days_around.return_value = [(date(2026, 12, 17), PASTA_ID)]

    resp = client.get(_candidates_path(FRI), headers=local_auth_header)

    assert _ids(resp) == [str(TACOS_ID), str(STEW_ID), str(PASTA_ID)]
    assert [len(item["brokenRules"]) for item in resp.json()] == [0, 0, 1]


@pytest.mark.usefixtures("household")
def test_reroll_picks_among_the_recipes_the_day_prefers(client, mock_plan_repository, local_auth_header):
    for _ in range(5):
        mock_plan_repository.save_days.reset_mock()

        resp = client.post(_reroll_path(TUE), headers=local_auth_header)

        assert resp.status_code == 200, resp.text
        [placed] = mock_plan_repository.save_days.await_args.args[2]
        assert placed.dinner is not None and placed.dinner.recipe_id == STEW_ID


@pytest.mark.usefixtures("household")
def test_late_in_the_week_reroll_picks_a_recipe_without_fresh_ingredients(
    client, mock_plan_repository, local_auth_header, windows
):
    windows(early=1, late=3)
    picked = set()
    for _ in range(12):
        mock_plan_repository.save_days.reset_mock()

        resp = client.post(_reroll_path(FRI), headers=local_auth_header)

        assert resp.status_code == 200, resp.text
        [placed] = mock_plan_repository.save_days.await_args.args[2]
        picked.add(placed.dinner.recipe_id)

    assert picked <= {PASTA_ID, TACOS_ID}


@pytest.mark.usefixtures("household")
def test_reroll_falls_back_to_the_other_kind_when_the_preferred_recipes_are_gone(
    client, mock_plan_repository, mock_recipe_repository, local_auth_header
):
    # Gryta, the only fresh recipe, was deleted since the list was read: re-roll still fills the day.
    mock_recipe_repository.get_locked.side_effect = lambda household_id, recipe_id, for_change: (
        None if recipe_id == STEW_ID else locked(recipe_id)
    )

    resp = client.post(_reroll_path(TUE), headers=local_auth_header)

    assert resp.status_code == 200, resp.text
    [placed] = mock_plan_repository.save_days.await_args.args[2]
    assert placed.dinner is not None and placed.dinner.recipe_id in {PASTA_ID, TACOS_ID}
