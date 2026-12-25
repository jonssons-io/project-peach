"""
Request bodies whose names (and emojis) are trimmed before they are checked.

The contract's `Name` removes leading and trailing whitespace before the length is checked, but the generated
models check `minLength` and `maxLength` against the raw string. These subclasses strip it first, so a padded
100-character name is accepted and a blank one is 422. A recipe's instructions, source link, special tags and emoji
are trimmed too, and so are an event's note and special tag.
Routers take these. Services take the generated models.
"""

from typing import Annotated, Any

from pydantic import ConfigDict, Field, RootModel, field_validator

from app.generated.models import (
    ExtraItemInput,
    IngredientInput,
    LimitedTimeEventInput,
    MoreServingsEventInput,
    NeedLeftoversEventInput,
    NoCookingEventInput,
    NoDinnerEventInput,
    ProteinFamilyInput,
    RecipeImportInput,
    RecipeInput,
    SpecialEventInput,
    StoreCategoryInput,
    UsualItemCreateInput,
    UsualItemInput,
)


class RecipeImportBody(RecipeImportInput):
    model_config = ConfigDict(str_strip_whitespace=True)


class StoreCategoryBody(StoreCategoryInput):
    model_config = ConfigDict(str_strip_whitespace=True)


class UsualItemBody(UsualItemInput):
    model_config = ConfigDict(str_strip_whitespace=True)


class UsualItemCreateBody(UsualItemCreateInput):
    model_config = ConfigDict(str_strip_whitespace=True)


class ExtraItemBody(ExtraItemInput):
    model_config = ConfigDict(str_strip_whitespace=True)


class IngredientBody(IngredientInput):
    model_config = ConfigDict(str_strip_whitespace=True)


class ProteinFamilyBody(ProteinFamilyInput):
    model_config = ConfigDict(str_strip_whitespace=True)


def _strip(value: Any) -> Any:
    return value.strip() if isinstance(value, str) else value


class RecipeBody(RecipeInput):
    model_config = ConfigDict(str_strip_whitespace=True)

    # Tags and the emoji are generated as root models (SpecialTag, Emoji), which don't inherit this model's
    # str_strip_whitespace, so they are trimmed before their own lengths are checked.
    @field_validator("special_tags", mode="before")
    @classmethod
    def _strip_tags(cls, value: Any) -> Any:
        return [_strip(tag) for tag in value] if isinstance(value, list) else value

    @field_validator("emoji", mode="before")
    @classmethod
    def _strip_emoji(cls, value: Any) -> Any:
        return _strip(value)


_TRIMMED = ConfigDict(str_strip_whitespace=True)


class MoreServingsEventBody(MoreServingsEventInput):
    model_config = _TRIMMED


class LimitedTimeEventBody(LimitedTimeEventInput):
    model_config = _TRIMMED


class NeedLeftoversEventBody(NeedLeftoversEventInput):
    model_config = _TRIMMED


class SpecialEventBody(SpecialEventInput):
    model_config = _TRIMMED


class NoDinnerEventBody(NoDinnerEventInput):
    model_config = _TRIMMED


class NoCookingEventBody(NoCookingEventInput):
    model_config = _TRIMMED


class PlanEventBody(
    RootModel[
        Annotated[
            MoreServingsEventBody
            | LimitedTimeEventBody
            | NeedLeftoversEventBody
            | SpecialEventBody
            | NoDinnerEventBody
            | NoCookingEventBody,
            Field(discriminator="kind"),
        ]
    ]
):
    """The generated PlanEventInput, with each kind's note and tag trimmed. A note blank after that is null (the
    service's job)."""
