"""Settings request bodies shared by the unit and integration tests."""

from __future__ import annotations

from typing import Any

from app.weekdays import WEEKDAYS

DEFAULT_SETTINGS_JSON: dict[str, Any] = {
    "maxCookingMinutes": dict.fromkeys(WEEKDAYS),
    "proteinGapDays": 7,
    "proteinFamilyGapDays": 2,
    "recipeGapDays": 14,
    "favouriteRecipeGapDays": 14,
    "bigShoppingDay": "saturday",
    "weeklyShoppingDay": "saturday",
    "alwaysMakeLeftovers": False,
    "packTolerancePercent": 20,
    "defaultServings": 4,
    "dinnerCalendar": None,
}


def settings_body(**changes: Any) -> dict[str, Any]:
    """A valid settings body that differs from the defaults in every field but the calendar, with `changes` on top."""
    body: dict[str, Any] = {
        "maxCookingMinutes": {**dict.fromkeys(WEEKDAYS), "monday": 30, "wednesday": 45, "friday": 600},
        "proteinGapDays": 10,
        "proteinFamilyGapDays": 0,
        "recipeGapDays": 365,
        # TODO(#328): another value than the default, once the settings save it.
        "favouriteRecipeGapDays": 14,
        "bigShoppingDay": "thursday",
        "weeklyShoppingDay": "monday",
        "alwaysMakeLeftovers": True,
        "packTolerancePercent": 0,
        "defaultServings": 6,
        "dinnerCalendar": None,
    }
    return body | changes
