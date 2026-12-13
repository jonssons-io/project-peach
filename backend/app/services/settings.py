"""Settings service — the household's global settings, with the defaults for a household that never saved any."""

from __future__ import annotations

import logging

from fastapi import HTTPException, status

from app.generated.models import DinnerCalendarInput, HouseholdSettings, HouseholdSettingsInput
from app.repositories.protocols import SettingsRepositoryProtocol, StoredDinnerCalendar, StoredSettings
from app.services.household import Household
from app.weekdays import WEEKDAYS

logger = logging.getLogger(__name__)

# The defaults. The gaps and the pack tolerance come from Features and Decisions in AFFiNE; the rest are the
# frontend's defaults from #43.
DEFAULT_SETTINGS = StoredSettings(
    max_cooking_minutes=dict.fromkeys(WEEKDAYS),
    protein_gap_days=7,
    protein_family_gap_days=2,
    recipe_gap_days=14,
    big_shopping_day="saturday",
    weekly_shopping_day="saturday",
    always_make_leftovers=False,
    pack_tolerance_percent=20,
    default_servings=4,
    dinner_calendar=None,
)


def to_model(settings: StoredSettings) -> HouseholdSettings:
    calendar = settings.dinner_calendar
    return HouseholdSettings.model_validate(
        {
            "maxCookingMinutes": settings.max_cooking_minutes,
            "proteinGapDays": settings.protein_gap_days,
            "proteinFamilyGapDays": settings.protein_family_gap_days,
            "recipeGapDays": settings.recipe_gap_days,
            "bigShoppingDay": settings.big_shopping_day,
            "weeklyShoppingDay": settings.weekly_shopping_day,
            "alwaysMakeLeftovers": settings.always_make_leftovers,
            "packTolerancePercent": settings.pack_tolerance_percent,
            "defaultServings": settings.default_servings,
            "dinnerCalendar": None
            if calendar is None
            else {
                "calendarId": calendar.calendar_id,
                "calendarName": calendar.calendar_name,
                "colorId": calendar.color_id,
                "connectedByUserId": calendar.connected_by_user_id,
                # TODO(#82): the sync's problem, stored once the sync is built. Until then nothing writes, so none.
                "problem": None,
            },
        }
    )


class SettingsService:
    def __init__(self, settings_repo: SettingsRepositoryProtocol) -> None:
        self._settings_repo = settings_repo

    async def get(self, household: Household) -> HouseholdSettings:
        """The household's settings, or the defaults if it has never saved any. Reading never stores anything."""
        stored = await self._settings_repo.get(household.id)
        return to_model(stored or DEFAULT_SETTINGS)

    async def update(self, household: Household, update: HouseholdSettingsInput) -> HouseholdSettings:
        """Replace the household's settings, and return them as saved."""
        current = await self._settings_repo.get(household.id)
        current_calendar = current.dinner_calendar if current else None
        settings = StoredSettings(
            max_cooking_minutes=update.max_cooking_minutes.model_dump(),
            protein_gap_days=update.protein_gap_days,
            protein_family_gap_days=update.protein_family_gap_days,
            recipe_gap_days=update.recipe_gap_days,
            big_shopping_day=update.big_shopping_day.value,
            weekly_shopping_day=update.weekly_shopping_day.value,
            always_make_leftovers=update.always_make_leftovers,
            pack_tolerance_percent=update.pack_tolerance_percent,
            default_servings=update.default_servings,
            dinner_calendar=self._dinner_calendar(update.dinner_calendar, current_calendar),
        )
        await self._settings_repo.save(household.id, settings)
        logger.info("Settings saved | household=%s user=%s", household.id, household.user_id)
        return to_model(settings)

    def _dinner_calendar(
        self,
        choice: DinnerCalendarInput | None,
        current: StoredDinnerCalendar | None,
    ) -> StoredDinnerCalendar | None:
        if choice is None:
            return None
        if current is not None and choice.calendar_id == current.calendar_id:
            # The same calendar keeps its name and its writer; only the colour can change.
            return StoredDinnerCalendar(
                calendar_id=current.calendar_id,
                calendar_name=current.calendar_name,
                color_id=choice.color_id.value,
                connected_by_user_id=current.connected_by_user_id,
            )
        # TODO(#82): a new calendar needs the caller's Google token from Clerk, to check that they can add events to
        # it (422 if not, or if they haven't granted the calendar scopes) and to read its name. Pass the caller's
        # Household in here and store it with connected_by_user_id=household.user_id. Until #82 builds that, a new
        # calendar can't be saved.
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Google Calendar sync isn't available yet, so a new dinner calendar can't be saved.",
        )
