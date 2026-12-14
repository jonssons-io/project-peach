"""Ingredient lines for review: read each line (app/line_parser.py), match it to the household's ingredients
(app/ingredient_matcher.py) and answer the contract's `IngredientLineDraft`. Used by the import and the paste box.

It only reads: no ingredient is created and nothing is saved.
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from fastapi import HTTPException

from app.generated.models import BaseUnit, BaseUnitAmount, IngredientLineDraft
from app.ingredient_matcher import IngredientMatcher
from app.line_parser import parse_line
from app.recipe_reader import MAX_LINE, ReadLine, is_heading_line
from app.repositories.protocols import IngredientRepositoryProtocol

MAX_PASTED_LINES = 100


class IngredientLineService:
    def __init__(self, ingredient_repo: IngredientRepositoryProtocol) -> None:
        self._ingredients = ingredient_repo

    async def draft_lines(self, household_id: str, lines: Sequence[ReadLine]) -> list[IngredientLineDraft]:
        """One draft per line, in order. A heading has nothing but its text."""
        ingredients = await self._ingredients.list_for_household(household_id)
        base_units = {ingredient.id: ingredient.base_unit for ingredient in ingredients}
        matcher = IngredientMatcher((ingredient.id, ingredient.name) for ingredient in ingredients)
        return [_draft(line, matcher, base_units) for line in lines]

    async def parse_text(self, household_id: str, text: str) -> list[IngredientLineDraft]:
        """The drafts of pasted text, one per non-blank line, in order. 422 (no code) for no line or too many."""
        lines = [" ".join(raw.split()) for raw in text.splitlines()]
        read = [_pasted(line) for line in lines if line]
        if not read:
            raise HTTPException(422, "There is no ingredient line to read.")
        if len(read) > MAX_PASTED_LINES:
            raise HTTPException(422, f"At most {MAX_PASTED_LINES} lines can be read at a time.")
        return await self.draft_lines(household_id, read)


def _pasted(line: str) -> ReadLine:
    if is_heading_line(line):
        return ReadLine(line.rstrip(":").rstrip()[:MAX_LINE], True)
    return ReadLine(line[:MAX_LINE].rstrip(), False)


def _draft(line: ReadLine, matcher: IngredientMatcher[UUID], base_units: dict[UUID, BaseUnit]) -> IngredientLineDraft:
    if line.heading:
        return IngredientLineDraft(
            text=line.text,
            heading=True,
            name=None,
            quantity=None,
            unit=None,
            approximate=False,
            measured=None,
            ingredientId=None,
            amount=None,
            flagged=False,
        )
    parsed = parse_line(line.text)
    measured = (
        None
        if parsed.measured_amount is None or parsed.measured_unit is None
        else BaseUnitAmount(amount=parsed.measured_amount, unit=parsed.measured_unit)
    )
    # A line naming several ingredients (`salt och peppar`) gets no suggestion: one of them would hide the others.
    ingredient_id = None if parsed.several else matcher.match(parsed.name)
    # Only the same kind of unit converts: grams for grams, millilitres for millilitres, pieces for pieces.
    same_kind = measured is not None and ingredient_id is not None and base_units[ingredient_id] == measured.unit
    amount = measured.amount if same_kind and measured is not None else None
    return IngredientLineDraft(
        text=line.text,
        heading=False,
        name=parsed.name,
        quantity=parsed.quantity,
        unit=parsed.unit,
        approximate=parsed.approximate,
        measured=measured,
        ingredientId=ingredient_id,
        amount=amount,
        flagged=amount is None,
    )
