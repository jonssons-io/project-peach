"""Unit-test fixtures: the app with its repositories and the push sender replaced by mocks."""

from collections.abc import Iterator
from datetime import UTC, date, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.repositories.deps import (
    get_event_repository,
    get_freezer_meal_repository,
    get_freezer_pack_repository,
    get_freezer_reminder_repository,
    get_household_repository,
    get_ingredient_repository,
    get_join_link_repository,
    get_plan_repository,
    get_protein_family_repository,
    get_push_subscription_repository,
    get_recipe_repository,
    get_settings_repository,
    get_shopping_repository,
    get_status_repository,
    get_store_category_repository,
    get_thaw_reminder_repository,
    get_usual_item_repository,
)
from app.services.deps import (
    get_calendar_sync_trigger,
    get_clerk_client,
    get_google_calendar_client,
    get_push_sender,
    get_recipe_import_service,
    get_shopping_changes,
)
from app.services.ingredient_lines import IngredientLineService
from app.services.recipe_import import RecipeImportService
from app.services.shopping import NoShoppingChanges
from tests.clerk_helpers import FakeClerk
from tests.google_helpers import FakeGoogle


@pytest.fixture
def mock_status_repository() -> MagicMock:
    """A mock that implements StatusRepositoryProtocol."""
    repo = MagicMock()
    repo.get_value = AsyncMock(return_value="Hello from Peach")
    return repo


@pytest.fixture
def mock_household_repository() -> MagicMock:
    """A mock that implements HouseholdRepositoryProtocol."""
    repo = MagicMock()
    repo.ensure = AsyncMock(return_value=None)
    repo.delete = AsyncMock(return_value=True)
    return repo


@pytest.fixture
def mock_push_subscription_repository() -> MagicMock:
    """A mock that implements PushSubscriptionRepositoryProtocol, with no subscriptions stored."""
    repo = MagicMock()
    repo.upsert = AsyncMock(return_value=None)
    repo.list_for_household = AsyncMock(return_value=[])
    repo.delete = AsyncMock(return_value=None)
    return repo


@pytest.fixture
def mock_usual_item_repository() -> MagicMock:
    """A mock that implements UsualItemRepositoryProtocol, with no usual items stored."""
    repo = MagicMock()
    repo.list_for_household = AsyncMock(return_value=[])
    repo.get = AsyncMock(return_value=None)
    repo.create = AsyncMock()
    repo.update = AsyncMock(return_value=None)
    repo.delete = AsyncMock(return_value=False)
    return repo


@pytest.fixture
def mock_settings_repository() -> MagicMock:
    """A mock that implements SettingsRepositoryProtocol, for a household that has never saved its settings."""
    repo = MagicMock()
    repo.get = AsyncMock(return_value=None)
    repo.save = AsyncMock(return_value=None)
    return repo


@pytest.fixture
def mock_store_category_repository() -> MagicMock:
    """A mock that implements StoreCategoryRepositoryProtocol, with no store categories stored."""
    repo = MagicMock()
    repo.lock_order = AsyncMock(return_value=None)
    repo.list_for_household = AsyncMock(return_value=[])
    repo.exists = AsyncMock(return_value=True)
    repo.create = AsyncMock()
    repo.set_order = AsyncMock(return_value=None)
    repo.rename = AsyncMock(return_value=None)
    return repo


@pytest.fixture
def mock_ingredient_repository() -> MagicMock:
    """A mock that implements IngredientRepositoryProtocol, with no ingredients stored."""
    repo = MagicMock()
    repo.list_for_household = AsyncMock(return_value=[])
    repo.protein_families = AsyncMock(return_value={})
    repo.create = AsyncMock()
    repo.get_locked = AsyncMock(return_value=None)
    repo.update = AsyncMock(return_value=None)
    repo.get_locked = AsyncMock(return_value=None)
    repo.delete = AsyncMock(return_value=False)
    return repo


@pytest.fixture
def mock_freezer_pack_repository() -> MagicMock:
    """A mock that implements FreezerPackRepositoryProtocol, with an empty freezer."""
    repo = MagicMock()
    repo.list_for_household = AsyncMock(return_value=[])
    repo.count_for_ingredient = AsyncMock(return_value=0)
    repo.protein_totals = AsyncMock(return_value={})

    # Locking the packs returns what `list_for_household` does, whatever a test sets it to.
    async def lock_all(household_id: str):
        return await repo.list_for_household(household_id)

    repo.lock_all = AsyncMock(side_effect=lock_all)
    repo.deductions = AsyncMock(return_value=[])
    repo.write_deductions = AsyncMock()
    repo.settle_past = AsyncMock()
    repo.set_counted = AsyncMock()
    repo.create = AsyncMock()
    repo.update = AsyncMock(return_value=None)
    repo.delete = AsyncMock(return_value=False)
    return repo


@pytest.fixture
def mock_protein_family_repository() -> MagicMock:
    """A mock that implements ProteinFamilyRepositoryProtocol, where every family id asked about exists."""
    repo = MagicMock()
    repo.list_for_household = AsyncMock(return_value=[])
    repo.exists = AsyncMock(return_value=True)
    repo.create = AsyncMock()
    repo.update = AsyncMock(return_value=None)
    repo.delete = AsyncMock(return_value=False)
    return repo


@pytest.fixture
def mock_recipe_repository() -> MagicMock:
    """A mock that implements RecipeRepositoryProtocol, with no recipes stored and no ingredient used."""
    repo = MagicMock()
    repo.list_for_household = AsyncMock(return_value=[])
    repo.get = AsyncMock(return_value=None)
    repo.create = AsyncMock()
    repo.update = AsyncMock(return_value=None)
    repo.delete = AsyncMock(return_value=False)
    repo.list_contents = AsyncMock(return_value=[])
    repo.names_using_ingredient = AsyncMock(return_value=[])
    repo.names_with_ingredient_side = AsyncMock(return_value=[])
    repo.get_locked = AsyncMock(return_value=None)
    repo.list_for_planning = AsyncMock(return_value=[])
    repo.list_sides_for_planning = AsyncMock(return_value=[])
    repo.has_special_tag = AsyncMock(return_value=False)
    return repo


@pytest.fixture
def mock_shopping_repository() -> MagicMock:
    """A mock that implements ShoppingRepositoryProtocol, with no lists stored."""
    repo = MagicMock()
    repo.lock_lists = AsyncMock(return_value=[])
    repo.lists = AsyncMock(return_value=[])
    repo.items = AsyncMock(return_value=[])
    repo.create_lists = AsyncMock()
    repo.set_needs = AsyncMock()
    repo.update_list = AsyncMock()
    repo.delete_lists = AsyncMock()
    repo.insert_items = AsyncMock()
    repo.update_item = AsyncMock()
    repo.delete_items = AsyncMock()
    repo.households_to_rebuild = AsyncMock(return_value=[])
    return repo


@pytest.fixture
def mock_freezer_meal_repository() -> MagicMock:
    """A mock that implements FreezerMealRepositoryProtocol, with no meals stored."""
    repo = MagicMock()
    repo.list_for_household = AsyncMock(return_value=[])
    repo.get_locked = AsyncMock(return_value=None)
    repo.count_for_recipe = AsyncMock(return_value=0)
    repo.lock_for_reserving = AsyncMock(return_value=set())
    repo.available = AsyncMock(return_value=[])
    repo.reserved_days = AsyncMock(return_value={})
    repo.planner_reserved = AsyncMock(return_value=set())
    repo.planned_from_of = AsyncMock(return_value={})
    repo.planned_box = AsyncMock(return_value=None)
    repo.sync_planned = AsyncMock()
    repo.eat_past = AsyncMock(return_value=False)
    repo.delete_eaten_for_recipe = AsyncMock()
    repo.create = AsyncMock()
    repo.update = AsyncMock(return_value=None)
    repo.delete = AsyncMock(return_value=False)
    return repo


@pytest.fixture
def mock_plan_repository() -> MagicMock:
    """A mock that implements PlanRepositoryProtocol, on 14 December 2026, with no plans stored."""
    repo = MagicMock()
    repo.today = AsyncMock(return_value=date(2026, 12, 14))
    repo.now = AsyncMock(return_value=datetime(2026, 12, 14, 11, 0, tzinfo=UTC))
    repo.lock_plans = AsyncMock(return_value=None)
    repo.get = AsyncMock(return_value=None)
    repo.find_current = AsyncMock(return_value=None)
    repo.get_hand = AsyncMock(return_value=None)
    repo.planned_days_between = AsyncMock(return_value=[])
    repo.save_hand_day = AsyncMock(return_value=None)
    repo.delete_hand_day = AsyncMock(return_value=False)
    repo.last_planned = AsyncMock(return_value={})
    repo.replace_draft = AsyncMock()
    repo.merge_draft = AsyncMock()
    repo.activate = AsyncMock()
    repo.delete = AsyncMock(return_value=False)
    repo.clear_days = AsyncMock(return_value=False)
    repo.release_recipe = AsyncMock(return_value=None)
    repo.set_sides = AsyncMock(return_value=None)
    repo.set_day_sides = AsyncMock(return_value=None)
    repo.save_days = AsyncMock(return_value=None)
    repo.cooking_days_around = AsyncMock(return_value=[])
    return repo


@pytest.fixture
def mock_event_repository() -> MagicMock:
    """A mock that implements EventRepositoryProtocol, with no events stored and no meal reserved."""
    repo = MagicMock()
    repo.list_between = AsyncMock(return_value=[])
    repo.get = AsyncMock(return_value=None)
    repo.reserved = AsyncMock(return_value={})
    repo.create = AsyncMock()
    repo.update = AsyncMock(return_value=None)
    repo.delete = AsyncMock(return_value=False)
    repo.delete_without_meals = AsyncMock(return_value=[])
    return repo


@pytest.fixture
def mock_freezer_reminder_repository() -> MagicMock:
    """A mock that implements FreezerReminderRepositoryProtocol's preference, for a user who never saved it."""
    repo = MagicMock()
    repo.get_preference = AsyncMock(return_value=None)
    repo.save_preference = AsyncMock(return_value=None)
    return repo


@pytest.fixture
def mock_thaw_reminder_repository() -> MagicMock:
    """A mock that implements ThawReminderRepositoryProtocol's preference, for a user who never saved it."""
    repo = MagicMock()
    repo.get_preference = AsyncMock(return_value=None)
    repo.save_preference = AsyncMock(return_value=None)
    return repo


@pytest.fixture
def mock_push_sender() -> MagicMock:
    """A mock that implements PushSenderProtocol. Nothing reaches a push service in unit tests."""
    sender = MagicMock()
    sender.send_many = AsyncMock(return_value=[])
    return sender


@pytest.fixture
def mock_join_link_repository() -> MagicMock:
    """A mock that implements JoinLinkRepositoryProtocol, with no join links stored."""
    repo = MagicMock()
    repo.replace = AsyncMock()
    repo.get_working_for_household = AsyncMock(return_value=None)
    repo.get_working = AsyncMock(return_value=None)
    repo.mark_used = AsyncMock(return_value=None)
    repo.delete = AsyncMock(return_value=None)
    return repo


@pytest.fixture
def fake_clerk() -> FakeClerk:
    """Clerk's Backend API, in memory. Nothing reaches Clerk in unit tests."""
    return FakeClerk()


@pytest.fixture
def fake_google() -> FakeGoogle:
    """The Google Calendar API, in memory. Nothing reaches Google in unit tests."""
    return FakeGoogle()


@pytest.fixture
def calendar_sync() -> MagicMock:
    """The calendar sync trigger: tests check which households a request woke the sync for."""
    return MagicMock()


@pytest.fixture
def fake_page_fetcher() -> MagicMock:
    """The recipe import's page fetcher: no network. Tests set `fetch` to the page's HTML or an error to raise."""
    fetcher = MagicMock()
    fetcher.fetch = AsyncMock(return_value="<html></html>")
    return fetcher


@pytest.fixture
def client(
    mock_status_repository: MagicMock,
    mock_household_repository: MagicMock,
    mock_push_subscription_repository: MagicMock,
    mock_settings_repository: MagicMock,
    mock_push_sender: MagicMock,
    mock_store_category_repository: MagicMock,
    mock_usual_item_repository: MagicMock,
    mock_ingredient_repository: MagicMock,
    mock_protein_family_repository: MagicMock,
    mock_freezer_pack_repository: MagicMock,
    mock_recipe_repository: MagicMock,
    mock_freezer_meal_repository: MagicMock,
    mock_shopping_repository: MagicMock,
    mock_join_link_repository: MagicMock,
    fake_clerk: FakeClerk,
    mock_plan_repository: MagicMock,
    fake_google: FakeGoogle,
    calendar_sync: MagicMock,
    mock_event_repository: MagicMock,
    fake_page_fetcher: MagicMock,
    mock_thaw_reminder_repository: MagicMock,
    mock_freezer_reminder_repository: MagicMock,
) -> Iterator[TestClient]:
    """TestClient with real auth and mocked repositories. Unhandled errors become responses, as in production."""
    overrides = {
        get_status_repository: lambda: mock_status_repository,
        get_household_repository: lambda: mock_household_repository,
        get_push_subscription_repository: lambda: mock_push_subscription_repository,
        get_settings_repository: lambda: mock_settings_repository,
        get_push_sender: lambda: mock_push_sender,
        get_store_category_repository: lambda: mock_store_category_repository,
        get_usual_item_repository: lambda: mock_usual_item_repository,
        get_ingredient_repository: lambda: mock_ingredient_repository,
        get_protein_family_repository: lambda: mock_protein_family_repository,
        get_freezer_pack_repository: lambda: mock_freezer_pack_repository,
        get_recipe_repository: lambda: mock_recipe_repository,
        get_freezer_meal_repository: lambda: mock_freezer_meal_repository,
        get_shopping_repository: lambda: mock_shopping_repository,
        get_join_link_repository: lambda: mock_join_link_repository,
        get_clerk_client: lambda: fake_clerk,
        get_plan_repository: lambda: mock_plan_repository,
        get_google_calendar_client: lambda: fake_google,
        get_calendar_sync_trigger: lambda: calendar_sync,
        get_shopping_changes: lambda: NoShoppingChanges(),
        get_event_repository: lambda: mock_event_repository,
        get_recipe_import_service: lambda: RecipeImportService(
            fake_page_fetcher, IngredientLineService(mock_ingredient_repository)
        ),
        get_thaw_reminder_repository: lambda: mock_thaw_reminder_repository,
        get_freezer_reminder_repository: lambda: mock_freezer_reminder_repository,
    }
    app.dependency_overrides.update(overrides)
    try:
        with TestClient(app, raise_server_exceptions=False) as test_client:
            yield test_client
    finally:
        for dependency in overrides:
            app.dependency_overrides.pop(dependency, None)
