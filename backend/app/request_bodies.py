"""
Request bodies whose names (and emojis) are trimmed before they are checked.

The contract's `Name` removes leading and trailing whitespace before the length is checked, but the generated
models check `minLength` and `maxLength` against the raw string. These subclasses strip it first, so a padded
100-character name is accepted and a blank one is 422. A recipe's instructions and source link are trimmed too.
Routers take these. Services take the generated models.
"""

from pydantic import ConfigDict

from app.generated.models import IngredientInput, ProteinFamilyInput, RecipeInput, StoreCategoryInput


class StoreCategoryBody(StoreCategoryInput):
    model_config = ConfigDict(str_strip_whitespace=True)


class IngredientBody(IngredientInput):
    model_config = ConfigDict(str_strip_whitespace=True)


class ProteinFamilyBody(ProteinFamilyInput):
    model_config = ConfigDict(str_strip_whitespace=True)


class RecipeBody(RecipeInput):
    model_config = ConfigDict(str_strip_whitespace=True)
