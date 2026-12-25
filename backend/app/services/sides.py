"""A dinner's sides, and how much of everything a dinner takes: the one place the recipe's and its sides' amounts are
scaled. Shopping, freezer packs, thaw reminders and the plan's answers all use it, so they always agree.

Everything follows the dinner's servings. A side's servings and amount are for the main's base servings, so a side
recipe for 5 with a main for 3 is made for 10 when the dinner is 6. The factors are kept as whole numbers, and the
caller adds an ingredient's amounts up before it rounds.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from uuid import UUID

from app.repositories.protocols import (
    IngredientSideFields,
    MainSide,
    PreferredSideFields,
    RecipeSideFields,
    StoredRecipe,
)
from app.services.packs import Part

# Amounts are stored and answered with four decimals.
QUANTUM = Decimal("0.0001")


def rounded(total: Fraction) -> Decimal:
    return (Decimal(total.numerator) / Decimal(total.denominator)).quantize(QUANTUM, rounding=ROUND_HALF_UP)


def served(recipe: StoredRecipe, sides: Iterable[PreferredSideFields]) -> list[MainSide]:
    """The dinner's sides as its recipe has them, in the order they are shown: the always served ones first, then the
    varied, each in the recipe's order. One the recipe doesn't have is left out."""
    chosen = set(sides)
    return in_order(side for side in recipe.sides if side.side in chosen)


def in_order(sides: Iterable[MainSide]) -> list[MainSide]:
    return sorted(sides, key=lambda side: not side.always)


def side_servings(recipe: StoredRecipe, side: MainSide, servings: int) -> Fraction:
    """How many servings of a side recipe a dinner of `servings` makes."""
    return Fraction((side.servings or recipe.servings) * servings, recipe.servings)


def side_amount(recipe: StoredRecipe, side: MainSide, servings: int) -> Fraction | None:
    """How much of a plain ingredient a dinner of `servings` makes, or None for a side without an amount."""
    return None if side.amount is None else Fraction(side.amount) * servings / recipe.servings


def dinner_parts(
    recipes: Mapping[UUID, StoredRecipe], recipe_id: UUID, servings: int, sides: Sequence[PreferredSideFields] = ()
) -> list[Part]:
    """What a dinner takes: its recipe's lines, and those of its sides, each with the factor it is scaled by. A plain
    ingredient side without an amount takes nothing here (see `unmeasured`). Empty when the recipe is gone."""
    recipe = recipes.get(recipe_id)
    if recipe is None:
        return []
    parts: list[Part] = [([(line.ingredient_id, line.amount) for line in recipe.lines], recipe.servings, servings)]
    for side in served(recipe, sides):
        match side.side:
            case RecipeSideFields(recipe_id=side_id) if side_id in recipes:
                side_recipe = recipes[side_id]
                parts.append(
                    (
                        [(line.ingredient_id, line.amount) for line in side_recipe.lines],
                        side_recipe.servings * recipe.servings,
                        (side.servings or recipe.servings) * servings,
                    )
                )
            case IngredientSideFields(ingredient_id=ingredient_id) if side.amount is not None:
                parts.append(([(ingredient_id, side.amount)], recipe.servings, servings))
    return parts


def unmeasured(
    recipes: Mapping[UUID, StoredRecipe], recipe_id: UUID, sides: Sequence[PreferredSideFields]
) -> list[UUID]:
    """The ingredients of the dinner's plain sides that have no amount (saved before sides had amounts)."""
    recipe = recipes.get(recipe_id)
    if recipe is None:
        return []
    return [
        side.side.ingredient_id
        for side in served(recipe, sides)
        if isinstance(side.side, IngredientSideFields) and side.amount is None
    ]
