"""What the planner never uses (#391): side recipes no main has, and ingredients that only those, or no recipe at all,
have.

The one place it is worked out. The recipe, ingredient and freezer answers all read it here, so they can't disagree.
It needs only a RecipeRepository and a household id, so a background worker can use it too.
"""

from __future__ import annotations

from collections.abc import Iterable
from uuid import UUID

from app.generated.models import UnusedIngredient, UnusedSide
from app.repositories.protocols import RecipeContents, RecipeRepositoryProtocol


class Unused:
    """What one household's recipes leave unused. `contents` is every recipe the household has, sorted by name A–Ö."""

    def __init__(self, contents: Iterable[RecipeContents]) -> None:
        recipes = list(contents)
        sides_of_mains = {side_id for recipe in recipes for side_id in recipe.side_recipe_ids}
        self._sides = {recipe.id for recipe in recipes if recipe.is_side and recipe.id not in sides_of_mains}
        # The ingredients the planner can use, and for each ingredient in an unused side, those sides in name order.
        self._used: set[UUID] = set()
        self._only_in: dict[UUID, list[RecipeContents]] = {}
        for recipe in recipes:
            if recipe.id not in self._sides:
                self._used |= recipe.ingredient_ids
                continue
            for ingredient_id in recipe.ingredient_ids:
                self._only_in.setdefault(ingredient_id, []).append(recipe)

    def recipe(self, recipe_id: UUID) -> bool:
        """Whether it is a side recipe that no main has among its sides. Never true for a main."""
        return recipe_id in self._sides

    def ingredient(self, ingredient_id: UUID) -> UnusedIngredient | None:
        """Why the planner never uses the ingredient, or None when it does.

        `sides` are the unused sides that have it. It is empty only when no recipe at all has the ingredient, neither
        in its lines nor among its sides.
        """
        if ingredient_id in self._used:
            return None
        sides = self._only_in.get(ingredient_id, [])
        return UnusedIngredient(sides=[UnusedSide(recipeId=side.id, name=side.name) for side in sides])


async def find_unused(recipes: RecipeRepositoryProtocol, household_id: str) -> Unused:
    """What the household's recipes leave unused right now. One query, whatever the number of recipes."""
    return Unused(await recipes.list_contents(household_id))
