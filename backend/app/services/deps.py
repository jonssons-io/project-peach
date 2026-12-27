"""FastAPI dependencies that provide service instances."""

from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.calendar_worker import CalendarSyncTrigger
from app.clerk import ClerkClientProtocol, HttpClerkClient
from app.config import settings
from app.db import get_db
from app.google_calendar import GoogleCalendarClientProtocol, HttpGoogleCalendarClient
from app.live_shopping import ShoppingChangesAfterCommit
from app.page_fetcher import PageFetcher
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
from app.repositories.events import EventRepository
from app.repositories.freezer_meals import FreezerMealRepository
from app.repositories.freezer_packs import FreezerPackRepository
from app.repositories.freezer_reminders import FreezerReminderRepository
from app.repositories.ingredients import IngredientRepository
from app.repositories.plans import PlanRepository
from app.repositories.protocols import (
    EventRepositoryProtocol,
    FreezerMealRepositoryProtocol,
    FreezerPackRepositoryProtocol,
    FreezerReminderRepositoryProtocol,
    HouseholdRepositoryProtocol,
    IngredientRepositoryProtocol,
    JoinLinkRepositoryProtocol,
    PlanRepositoryProtocol,
    ProteinFamilyRepositoryProtocol,
    PushSubscriptionRepositoryProtocol,
    RecipeRepositoryProtocol,
    SettingsRepositoryProtocol,
    ShoppingRepositoryProtocol,
    StatusRepositoryProtocol,
    StoreCategoryRepositoryProtocol,
    ThawReminderRepositoryProtocol,
    UsualItemRepositoryProtocol,
)
from app.repositories.push_subscriptions import PushSubscriptionRepository
from app.repositories.recipes import RecipeRepository
from app.repositories.settings import SettingsRepository
from app.repositories.shopping import ShoppingRepository
from app.repositories.thaw_reminders import ThawReminderRepository
from app.services.calendar import CalendarService
from app.services.calendar_trigger import CalendarSyncTriggerProtocol
from app.services.clerk_webhooks import ClerkWebhookService
from app.services.events import EventService
from app.services.freezer_meals import FreezerMealService
from app.services.freezer_packs import FreezerPackService
from app.services.freezer_reminders import FreezerPreferenceService, FreezerReminderService
from app.services.household import HouseholdService
from app.services.ingredient_lines import IngredientLineService
from app.services.ingredients import IngredientService
from app.services.join_links import JoinLinkService
from app.services.member_names import MemberNames
from app.services.planner import Freshness
from app.services.plans import PlanService
from app.services.protein_families import ProteinFamilyService
from app.services.push import PushService
from app.services.recipe_import import RecipeImportService
from app.services.recipes import RecipeService
from app.services.settings import SettingsService
from app.services.shopping import ShoppingChangesProtocol, ShoppingService
from app.services.status import StatusService
from app.services.store_categories import StoreCategoryService
from app.services.thaw_reminders import ThawMoments, ThawPreferenceService, ThawReminderService
from app.services.usual_items import UsualItemService
from app.services.web_push import PushSenderProtocol, WebPushSender


def get_status_service(
    status_repo: Annotated[StatusRepositoryProtocol, Depends(get_status_repository)],
) -> StatusService:
    """Return StatusService with its repository bound to the request session."""
    return StatusService(status_repo)


def get_household_service(
    household_repo: Annotated[HouseholdRepositoryProtocol, Depends(get_household_repository)],
) -> HouseholdService:
    """Return HouseholdService with its repository bound to the request session."""
    return HouseholdService(household_repo)


def get_clerk_webhook_service(
    household_service: Annotated[HouseholdService, Depends(get_household_service)],
) -> ClerkWebhookService:
    """Return ClerkWebhookService, deleting households through the request session."""
    return ClerkWebhookService(household_service)


@lru_cache(maxsize=1)
def get_push_sender() -> PushSenderProtocol:
    """The web push sender, signing with VAPID_PRIVATE_KEY. One for the whole app."""
    return WebPushSender(private_key=settings.vapid_private_key.get_secret_value(), subject=settings.vapid_subject)


def get_push_service(
    push_repo: Annotated[PushSubscriptionRepositoryProtocol, Depends(get_push_subscription_repository)],
    sender: Annotated[PushSenderProtocol, Depends(get_push_sender)],
) -> PushService:
    """Return PushService with its repository bound to the request session."""
    return PushService(push_repo, sender, extra_origins=settings.local_push_service_origins_list)


def get_ingredient_line_service(
    ingredient_repo: Annotated[IngredientRepositoryProtocol, Depends(get_ingredient_repository)],
) -> IngredientLineService:
    return IngredientLineService(ingredient_repo)


def get_recipe_import_service(
    lines: Annotated[IngredientLineService, Depends(get_ingredient_line_service)],
) -> RecipeImportService:
    """RecipeImportService with a page fetcher that may also reach the local fake recipe site (APP_ENV=local)."""
    return RecipeImportService(PageFetcher(allowed_origins=settings.local_import_fetch_origins_list), lines)


@lru_cache(maxsize=1)
def get_clerk_client() -> ClerkClientProtocol:
    """Clerk's Backend API, with CLERK_SECRET_KEY. One for the whole app."""
    return HttpClerkClient(secret_key=settings.clerk_secret_key, base_url=settings.clerk_api_url)


def get_calendar_sync_trigger(
    session: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> CalendarSyncTriggerProtocol:
    """Wakes the calendar sync once the request's session commits."""
    return CalendarSyncTrigger(session)


def get_shopping_changes(
    session: Annotated[AsyncSession, Depends(get_db, scope="function")],
) -> ShoppingChangesProtocol:
    """Tells the household's open phones about a change to its shopping lists once the request's session commits."""
    return ShoppingChangesAfterCommit(session)


@lru_cache(maxsize=1)
def get_google_calendar_client() -> GoogleCalendarClientProtocol:
    """The Google Calendar API, called with members' Google tokens. One for the whole app."""
    return HttpGoogleCalendarClient(base_url=settings.google_calendar_api_url)


def get_calendar_service(
    clerk: Annotated[ClerkClientProtocol, Depends(get_clerk_client)],
    google: Annotated[GoogleCalendarClientProtocol, Depends(get_google_calendar_client)],
) -> CalendarService:
    """Return CalendarService, reaching Google with the caller's token from Clerk."""
    return CalendarService(clerk, google)


def get_settings_service(
    settings_repo: Annotated[SettingsRepositoryProtocol, Depends(get_settings_repository)],
    calendars: Annotated[CalendarService, Depends(get_calendar_service)],
    calendar_sync: Annotated[CalendarSyncTriggerProtocol, Depends(get_calendar_sync_trigger)],
) -> SettingsService:
    """Return SettingsService with its repository bound to the request session."""
    return SettingsService(settings_repo, calendars, calendar_sync)


def get_store_category_service(
    store_category_repo: Annotated[StoreCategoryRepositoryProtocol, Depends(get_store_category_repository)],
) -> StoreCategoryService:
    """Return StoreCategoryService with its repository bound to the request session."""
    return StoreCategoryService(store_category_repo)


def get_usual_item_service(
    usual_item_repo: Annotated[UsualItemRepositoryProtocol, Depends(get_usual_item_repository)],
    store_category_repo: Annotated[StoreCategoryRepositoryProtocol, Depends(get_store_category_repository)],
) -> UsualItemService:
    """Return UsualItemService with its repositories bound to the request session."""
    return UsualItemService(usual_item_repo, store_category_repo)


def get_ingredient_service(
    ingredient_repo: Annotated[IngredientRepositoryProtocol, Depends(get_ingredient_repository)],
    store_category_repo: Annotated[StoreCategoryRepositoryProtocol, Depends(get_store_category_repository)],
    protein_family_repo: Annotated[ProteinFamilyRepositoryProtocol, Depends(get_protein_family_repository)],
    freezer_pack_repo: Annotated[FreezerPackRepositoryProtocol, Depends(get_freezer_pack_repository)],
    recipe_repo: Annotated[RecipeRepositoryProtocol, Depends(get_recipe_repository)],
    calendar_sync: Annotated[CalendarSyncTriggerProtocol, Depends(get_calendar_sync_trigger)],
) -> IngredientService:
    """Return IngredientService with its repositories bound to the request session."""
    return IngredientService(
        ingredient_repo,
        store_category_repo,
        protein_family_repo,
        freezer_pack_repo,
        recipe_repo,
        calendar_sync=calendar_sync,
    )


def get_protein_family_service(
    protein_family_repo: Annotated[ProteinFamilyRepositoryProtocol, Depends(get_protein_family_repository)],
    calendar_sync: Annotated[CalendarSyncTriggerProtocol, Depends(get_calendar_sync_trigger)],
) -> ProteinFamilyService:
    """Return ProteinFamilyService with its repository bound to the request session."""
    return ProteinFamilyService(protein_family_repo, calendar_sync=calendar_sync)


def get_freezer_pack_service(
    freezer_pack_repo: Annotated[FreezerPackRepositoryProtocol, Depends(get_freezer_pack_repository)],
    ingredient_repo: Annotated[IngredientRepositoryProtocol, Depends(get_ingredient_repository)],
    recipe_repo: Annotated[RecipeRepositoryProtocol, Depends(get_recipe_repository)],
) -> FreezerPackService:
    """Return FreezerPackService with its repositories bound to the request session."""
    return FreezerPackService(freezer_pack_repo, ingredient_repo, recipe_repo)


def get_recipe_service(
    recipe_repo: Annotated[RecipeRepositoryProtocol, Depends(get_recipe_repository)],
    ingredient_repo: Annotated[IngredientRepositoryProtocol, Depends(get_ingredient_repository)],
    freezer_meal_repo: Annotated[FreezerMealRepositoryProtocol, Depends(get_freezer_meal_repository)],
    plan_repo: Annotated[PlanRepositoryProtocol, Depends(get_plan_repository)],
    calendar_sync: Annotated[CalendarSyncTriggerProtocol, Depends(get_calendar_sync_trigger)],
) -> RecipeService:
    """Return RecipeService with its repositories bound to the request session."""
    return RecipeService(recipe_repo, ingredient_repo, freezer_meal_repo, plan_repo, calendar_sync=calendar_sync)


def get_freezer_meal_service(
    freezer_meal_repo: Annotated[FreezerMealRepositoryProtocol, Depends(get_freezer_meal_repository)],
    recipe_repo: Annotated[RecipeRepositoryProtocol, Depends(get_recipe_repository)],
) -> FreezerMealService:
    """Return FreezerMealService with its repositories bound to the request session."""
    return FreezerMealService(freezer_meal_repo, recipe_repo)


def get_join_link_service(
    join_link_repo: Annotated[JoinLinkRepositoryProtocol, Depends(get_join_link_repository)],
    clerk: Annotated[ClerkClientProtocol, Depends(get_clerk_client)],
) -> JoinLinkService:
    """Return JoinLinkService with its repository bound to the request session."""
    return JoinLinkService(join_link_repo, clerk)


def get_plan_service(
    plan_repo: Annotated[PlanRepositoryProtocol, Depends(get_plan_repository)],
    recipe_repo: Annotated[RecipeRepositoryProtocol, Depends(get_recipe_repository)],
    settings_repo: Annotated[SettingsRepositoryProtocol, Depends(get_settings_repository)],
    ingredient_repo: Annotated[IngredientRepositoryProtocol, Depends(get_ingredient_repository)],
    freezer_pack_repo: Annotated[FreezerPackRepositoryProtocol, Depends(get_freezer_pack_repository)],
    event_repo: Annotated[EventRepositoryProtocol, Depends(get_event_repository)],
    freezer_meal_repo: Annotated[FreezerMealRepositoryProtocol, Depends(get_freezer_meal_repository)],
    calendar_sync: Annotated[CalendarSyncTriggerProtocol, Depends(get_calendar_sync_trigger)],
    shopping_repo: Annotated[ShoppingRepositoryProtocol, Depends(get_shopping_repository)],
    shopping_changes: Annotated[ShoppingChangesProtocol, Depends(get_shopping_changes)],
) -> PlanService:
    """Return PlanService with its repositories bound to the request session."""
    return PlanService(
        plan_repo,
        recipe_repo,
        settings_repo,
        ingredient_repo,
        freezer_pack_repo,
        event_repo,
        freezer_meal_repo,
        calendar_sync=calendar_sync,
        freshness=Freshness(early_max_days=settings.fresh_early_max_days, late_min_days=settings.fresh_late_min_days),
        shopping=ShoppingService(shopping_repo, shopping_changes),
    )


@lru_cache(maxsize=1)
def get_member_names() -> MemberNames:
    """Members' first names from Clerk, remembered for an hour. One for the whole app."""
    return MemberNames(get_clerk_client())


def get_shopping_service(
    shopping_repo: Annotated[ShoppingRepositoryProtocol, Depends(get_shopping_repository)],
    shopping_changes: Annotated[ShoppingChangesProtocol, Depends(get_shopping_changes)],
    names: Annotated[MemberNames, Depends(get_member_names)],
) -> ShoppingService:
    """Return ShoppingService with its repository bound to the request session."""
    return ShoppingService(shopping_repo, shopping_changes, names)


def get_event_service(
    event_repo: Annotated[EventRepositoryProtocol, Depends(get_event_repository)],
    plan_repo: Annotated[PlanRepositoryProtocol, Depends(get_plan_repository)],
    recipe_repo: Annotated[RecipeRepositoryProtocol, Depends(get_recipe_repository)],
    freezer_meal_repo: Annotated[FreezerMealRepositoryProtocol, Depends(get_freezer_meal_repository)],
    plan_service: Annotated[PlanService, Depends(get_plan_service)],
    calendar_sync: Annotated[CalendarSyncTriggerProtocol, Depends(get_calendar_sync_trigger)],
) -> EventService:
    """Return EventService with its repositories bound to the request session."""
    return EventService(
        event_repo, plan_repo, recipe_repo, freezer_meal_repo, plan_service, calendar_sync=calendar_sync
    )


def get_thaw_preference_service(
    thaw_repo: Annotated[ThawReminderRepositoryProtocol, Depends(get_thaw_reminder_repository)],
) -> ThawPreferenceService:
    """Return ThawPreferenceService with its repository bound to the request session."""
    return ThawPreferenceService(thaw_repo)


def get_freezer_preference_service(
    freezer_reminder_repo: Annotated[FreezerReminderRepositoryProtocol, Depends(get_freezer_reminder_repository)],
) -> FreezerPreferenceService:
    """Return FreezerPreferenceService with its repository bound to the request session."""
    return FreezerPreferenceService(freezer_reminder_repo)


def plan_service_for(session: AsyncSession) -> PlanService:
    """A PlanService on its own session, for the workers (app/calendar_worker.py). Not a FastAPI dependency."""
    return PlanService(
        PlanRepository(session),
        RecipeRepository(session),
        SettingsRepository(session),
        IngredientRepository(session),
        FreezerPackRepository(session),
        EventRepository(session),
        FreezerMealRepository(session),
        shopping=ShoppingService(ShoppingRepository(session), ShoppingChangesAfterCommit(session)),
    )


def thaw_moments_for(session: AsyncSession) -> ThawMoments:
    """What the active plan wants thawed and when, on the worker's own session. Not a FastAPI dependency."""
    return ThawMoments(plan_service_for(session), RecipeRepository(session), IngredientRepository(session))


def thaw_reminder_service_for(session: AsyncSession) -> ThawReminderService:
    """The thaw reminder worker's service, on its own session (app/calendar_worker.py). Not a FastAPI dependency."""
    recipe_repo = RecipeRepository(session)
    ingredient_repo = IngredientRepository(session)
    plans = plan_service_for(session)
    return ThawReminderService(
        ThawReminderRepository(session),
        PushSubscriptionRepository(session),
        plans,
        recipe_repo,
        ingredient_repo,
        get_clerk_client(),
        get_push_sender(),
    )


def freezer_reminder_service_for(session: AsyncSession) -> FreezerReminderService:
    """The freezer reminder worker's service, on its own session (app/calendar_worker.py). Not a FastAPI dependency."""
    return FreezerReminderService(
        FreezerReminderRepository(session),
        PushSubscriptionRepository(session),
        FreezerPackRepository(session),
        RecipeRepository(session),
        IngredientRepository(session),
        get_clerk_client(),
        get_push_sender(),
    )
