"""
Request bodies whose names (and emojis) are trimmed before they are checked.

The contract's `Name` removes leading and trailing whitespace before the length is checked, but the generated
models check `minLength` and `maxLength` against the raw string. These subclasses strip it first, so a padded
100-character name is accepted and a blank one is 422. A recipe's instructions, source link, special tags and emoji
are trimmed too.
Routers take these. Services take the generated models.
"""

from typing import Any

from pydantic import ConfigDict, field_validator

from app.generated.models import IngredientInput, ProteinFamilyInput, RecipeInput, StoreCategoryInput


class StoreCategoryBody(StoreCategoryInput):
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
