"""The plan length suggestion: how many dinners the protein in the freezer covers. Plain code with no I/O."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from decimal import Decimal
from fractions import Fraction
from statistics import median
from uuid import UUID

from app.repositories.protocols import StoredRecipe
from app.services.recipes import main_protein

MAX_PLAN_DAYS = 42


def amounts_per_serving(recipes: Iterable[StoredRecipe]) -> dict[UUID, list[Fraction]]:
    """Per main protein, how much of it each main recipe uses per serving: its line's amount divided by its servings.

    The main protein is the one the API reports (`main_protein`). Sides and recipes without a protein are left out.
    """
    per_serving: dict[UUID, list[Fraction]] = defaultdict(list)
    for recipe in recipes:
        if recipe.is_side:
            continue
        protein = main_protein(recipe.main_protein_ingredient_id, recipe.protein_ingredient_ids)
        if protein is None:
            continue
        amount = sum((line.amount for line in recipe.lines if line.ingredient_id == protein), Decimal(0))
        if amount > 0:
            per_serving[protein].append(Fraction(amount) / recipe.servings)
    return dict(per_serving)


def freezer_dinners(totals: Mapping[UUID, int], per_serving: Mapping[UUID, list[Fraction]], *, servings: int) -> int:
    """
    How many whole dinners at `servings` the freezer's protein covers. `totals` is the packs' total size per protein.

    One dinner of a protein needs `servings` times the median amount per serving of the recipes that have it as
    their main protein. A protein no recipe has as its main protein covers none. Exact fractions, so 2 400 g at
    600 g a dinner is 4 dinners, not 3.
    """
    dinners = 0
    for ingredient_id, total in totals.items():
        amounts = per_serving.get(ingredient_id)
        if not amounts:
            continue
        need = median(amounts) * servings
        dinners += int(Fraction(total) // need)
    return dinners


def suggested_days(dinners: int) -> int | None:
    """A plan of one day per dinner, at most the longest plan. None when there is nothing to suggest from."""
    return min(dinners, MAX_PLAN_DAYS) if dinners > 0 else None
