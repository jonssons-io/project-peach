"""FastAPI dependencies that provide repository instances bound to the request session."""

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.repositories.calendar import CalendarRepository
from app.repositories.events import EventRepository
from app.repositories.freezer_meals import FreezerMealRepository
from app.repositories.freezer_packs import FreezerPackRepository
from app.repositories.freezer_reminders import FreezerReminderRepository
from app.repositories.household import HouseholdRepository
from app.repositories.ingredients import IngredientRepository
from app.repositories.join_links import JoinLinkRepository
from app.repositories.plans import PlanRepository
from app.repositories.protein_families import ProteinFamilyRepository
from app.repositories.push_subscriptions import PushSubscriptionRepository
from app.repositories.recipes import RecipeRepository
from app.repositories.settings import SettingsRepository
from app.repositories.shopping import ShoppingRepository
from app.repositories.status import StatusRepository
from app.repositories.store_categories import StoreCategoryRepository
from app.repositories.thaw_reminders import ThawReminderRepository
from app.repositories.usual_items import UsualItemRepository


def get_status_repository(
    session: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> StatusRepository:
    """Return a StatusRepository using the request's database session."""
    return StatusRepository(session)


def get_household_repository(
    session: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> HouseholdRepository:
    """Return a HouseholdRepository using the request's database session."""
    return HouseholdRepository(session)


def get_push_subscription_repository(
    session: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> PushSubscriptionRepository:
    """Return a PushSubscriptionRepository using the request's database session."""
    return PushSubscriptionRepository(session)


def get_settings_repository(
    session: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> SettingsRepository:
    """Return a SettingsRepository using the request's database session."""
    return SettingsRepository(session)


def get_store_category_repository(
    session: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> StoreCategoryRepository:
    """Return a StoreCategoryRepository using the request's database session."""
    return StoreCategoryRepository(session)


def get_usual_item_repository(
    session: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> UsualItemRepository:
    """Return a UsualItemRepository using the request's database session."""
    return UsualItemRepository(session)


def get_shopping_repository(
    session: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> ShoppingRepository:
    """Return a ShoppingRepository using the request's database session."""
    return ShoppingRepository(session)


def get_ingredient_repository(
    session: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> IngredientRepository:
    """Return an IngredientRepository using the request's database session."""
    return IngredientRepository(session)


def get_protein_family_repository(
    session: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> ProteinFamilyRepository:
    """Return a ProteinFamilyRepository using the request's database session."""
    return ProteinFamilyRepository(session)


def get_freezer_pack_repository(
    session: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> FreezerPackRepository:
    """Return a FreezerPackRepository using the request's database session."""
    return FreezerPackRepository(session)


def get_recipe_repository(
    session: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> RecipeRepository:
    """Return a RecipeRepository using the request's database session."""
    return RecipeRepository(session)


def get_freezer_meal_repository(
    session: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> FreezerMealRepository:
    """Return a FreezerMealRepository using the request's database session."""
    return FreezerMealRepository(session)


def get_join_link_repository(
    session: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> JoinLinkRepository:
    """Return a JoinLinkRepository using the request's database session."""
    return JoinLinkRepository(session)


def get_event_repository(
    session: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> EventRepository:
    """Return an EventRepository using the request's database session."""
    return EventRepository(session)


def get_plan_repository(
    session: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> PlanRepository:
    """Return a PlanRepository using the request's database session."""
    return PlanRepository(session)


def get_calendar_repository(
    session: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> CalendarRepository:
    """Return a CalendarRepository using the request's database session."""
    return CalendarRepository(session)


def get_thaw_reminder_repository(
    session: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> ThawReminderRepository:
    """Return a ThawReminderRepository using the request's database session."""
    return ThawReminderRepository(session)


def get_freezer_reminder_repository(
    session: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> FreezerReminderRepository:
    """Return a FreezerReminderRepository using the request's database session."""
    return FreezerReminderRepository(session)
