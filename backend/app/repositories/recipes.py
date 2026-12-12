"""Recipe repository — concrete implementation (007-recipes, 010-recipe-sides)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Recipe, RecipeLine, RecipeSide
from app.repositories.names import FOREIGN_KEY_VIOLATION, SORT_COLLATION, execute_unique, is_violation
from app.repositories.protocols import (
    IngredientSideFields,
    LockedRecipe,
    PreferredSideFields,
    RecipeFields,
    RecipeLineFields,
    RecipeSideFields,
    StoredRecipe,
    UnknownIngredientError,
    UnknownSideError,
)

NAME_INDEX = "recipes_household_name_key"
LINE_INGREDIENT_KEY = "recipe_lines_ingredient_fkey"
SIDE_INGREDIENT_KEY = "recipe_sides_ingredient_fkey"
SIDE_RECIPE_KEY = "recipe_sides_side_recipe_fkey"

_COLUMNS = (
    Recipe.id,
    Recipe.name,
    Recipe.servings,
    Recipe.cooking_minutes,
    Recipe.instructions,
    Recipe.source_url,
    Recipe.is_side,
)


def _stored(row, lines: Sequence[RecipeLineFields], sides: Sequence[PreferredSideFields]) -> StoredRecipe:
    return StoredRecipe(
        id=row.id,
        name=row.name,
        servings=row.servings,
        cooking_minutes=row.cooking_minutes,
        lines=tuple(lines),
        instructions=row.instructions,
        source_url=row.source_url,
        is_side=row.is_side,
        sides=tuple(sides),
    )


def _recipe_values(fields: RecipeFields) -> dict:
    return {
        "name": fields.name,
        "servings": fields.servings,
        "cooking_minutes": fields.cooking_minutes,
        "instructions": fields.instructions,
        "source_url": fields.source_url,
        "is_side": fields.is_side,
    }


def _side_values(side: PreferredSideFields) -> dict:
    match side:
        case IngredientSideFields(ingredient_id=ingredient_id):
            return {"ingredient_id": ingredient_id, "side_recipe_id": None}
        case RecipeSideFields(recipe_id=recipe_id):
            return {"ingredient_id": None, "side_recipe_id": recipe_id}


class RecipeRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_for_household(self, household_id: str) -> list[StoredRecipe]:
        recipes = await self._session.execute(
            select(*_COLUMNS)
            .where(Recipe.household_id == household_id)
            .order_by(Recipe.name.collate(SORT_COLLATION), Recipe.id)
        )
        rows = recipes.all()
        ids = [row.id for row in rows]
        lines = await self._lines(household_id, ids)
        sides = await self._sides(household_id, ids)
        return [_stored(row, lines[row.id], sides[row.id]) for row in rows]

    async def get(self, household_id: str, recipe_id: UUID) -> StoredRecipe | None:
        result = await self._session.execute(
            select(*_COLUMNS).where(Recipe.id == recipe_id, Recipe.household_id == household_id)
        )
        row = result.one_or_none()
        if row is None:
            return None
        lines = await self._lines(household_id, [recipe_id])
        sides = await self._sides(household_id, [recipe_id])
        return _stored(row, lines[recipe_id], sides[recipe_id])

    async def get_locked(self, household_id: str, recipe_id: UUID, *, for_change: bool) -> LockedRecipe | None:
        stmt = (
            select(Recipe.id, Recipe.is_side)
            .where(Recipe.id == recipe_id, Recipe.household_id == household_id)
            .with_for_update(read=not for_change)
        )
        row = (await self._session.execute(stmt)).one_or_none()
        return None if row is None else LockedRecipe(id=row.id, is_side=row.is_side)

    async def create(self, household_id: str, fields: RecipeFields) -> StoredRecipe:
        stmt = insert(Recipe).values(household_id=household_id, **_recipe_values(fields)).returning(*_COLUMNS)
        row = await execute_unique(self._session, stmt, NAME_INDEX)
        await self._insert_lines(household_id, row.id, fields.lines)
        await self._insert_sides(household_id, row.id, fields.sides)
        return _stored(row, fields.lines, fields.sides)

    async def update(self, household_id: str, recipe_id: UUID, fields: RecipeFields) -> StoredRecipe | None:
        # The recipe's own sides are replaced, and they go first: a recipe with sides can't become a side
        # (recipe_sides_recipe_fkey). A recipe saved as a main is taken off every main's sides, because a main
        # can't be a side (recipe_sides_side_recipe_fkey). For a recipe that already was a main that deletes nothing.
        await self._session.execute(
            delete(RecipeSide).where(RecipeSide.recipe_id == recipe_id, RecipeSide.household_id == household_id)
        )
        if not fields.is_side:
            await self._session.execute(
                delete(RecipeSide).where(
                    RecipeSide.side_recipe_id == recipe_id, RecipeSide.household_id == household_id
                )
            )
        stmt = (
            update(Recipe)
            .where(Recipe.id == recipe_id, Recipe.household_id == household_id)
            .values(**_recipe_values(fields), updated_at=func.now())
            .returning(*_COLUMNS)
        )
        row = await execute_unique(self._session, stmt, NAME_INDEX)
        if row is None:
            return None
        await self._session.execute(
            delete(RecipeLine).where(RecipeLine.recipe_id == recipe_id, RecipeLine.household_id == household_id)
        )
        await self._insert_lines(household_id, recipe_id, fields.lines)
        await self._insert_sides(household_id, recipe_id, fields.sides)
        return _stored(row, fields.lines, fields.sides)

    async def delete(self, household_id: str, recipe_id: UUID) -> bool:
        # The recipe's lines and sides go with it, and so does every main's side that is this recipe (ON DELETE
        # CASCADE).
        result = await self._session.execute(
            delete(Recipe).where(Recipe.id == recipe_id, Recipe.household_id == household_id).returning(Recipe.id)
        )
        return result.one_or_none() is not None

    async def names_using_ingredient(self, household_id: str, ingredient_id: UUID) -> list[str]:
        result = await self._session.execute(
            select(Recipe.name)
            .join(RecipeLine, (RecipeLine.recipe_id == Recipe.id) & (RecipeLine.household_id == Recipe.household_id))
            .where(Recipe.household_id == household_id, RecipeLine.ingredient_id == ingredient_id)
            .order_by(Recipe.name.collate(SORT_COLLATION), Recipe.id)
        )
        return list(result.scalars())

    async def names_with_ingredient_side(self, household_id: str, ingredient_id: UUID) -> list[str]:
        result = await self._session.execute(
            select(Recipe.name)
            .join(RecipeSide, (RecipeSide.recipe_id == Recipe.id) & (RecipeSide.household_id == Recipe.household_id))
            .where(Recipe.household_id == household_id, RecipeSide.ingredient_id == ingredient_id)
            .order_by(Recipe.name.collate(SORT_COLLATION), Recipe.id)
        )
        return list(result.scalars())

    async def _sides(self, household_id: str, recipe_ids: Sequence[UUID]) -> dict[UUID, list[PreferredSideFields]]:
        sides: dict[UUID, list[PreferredSideFields]] = defaultdict(list)
        if not recipe_ids:
            return sides
        result = await self._session.execute(
            select(RecipeSide.recipe_id, RecipeSide.ingredient_id, RecipeSide.side_recipe_id)
            .where(RecipeSide.household_id == household_id, RecipeSide.recipe_id.in_(recipe_ids))
            .order_by(RecipeSide.recipe_id, RecipeSide.position)
        )
        for row in result:
            side: PreferredSideFields = (
                RecipeSideFields(recipe_id=row.side_recipe_id)
                if row.ingredient_id is None
                else IngredientSideFields(ingredient_id=row.ingredient_id)
            )
            sides[row.recipe_id].append(side)
        return sides

    async def _insert_sides(self, household_id: str, recipe_id: UUID, sides: Sequence[PreferredSideFields]) -> None:
        """Insert the sides in order. A side whose ingredient is gone, or whose recipe is gone or no longer a side,
        since the service checked is UnknownSideError."""
        if not sides:
            return
        values = [
            {"recipe_id": recipe_id, "household_id": household_id, "position": position, **_side_values(side)}
            for position, side in enumerate(sides)
        ]
        try:
            async with self._session.begin_nested():
                await self._session.execute(insert(RecipeSide), values)
        except IntegrityError as exc:
            if any(is_violation(exc, FOREIGN_KEY_VIOLATION, key) for key in (SIDE_INGREDIENT_KEY, SIDE_RECIPE_KEY)):
                raise UnknownSideError from exc
            raise

    async def _lines(self, household_id: str, recipe_ids: Sequence[UUID]) -> dict[UUID, list[RecipeLineFields]]:
        lines: dict[UUID, list[RecipeLineFields]] = defaultdict(list)
        if not recipe_ids:
            return lines
        result = await self._session.execute(
            select(RecipeLine.recipe_id, RecipeLine.ingredient_id, RecipeLine.amount)
            .where(RecipeLine.household_id == household_id, RecipeLine.recipe_id.in_(recipe_ids))
            .order_by(RecipeLine.recipe_id, RecipeLine.position)
        )
        for row in result:
            lines[row.recipe_id].append(RecipeLineFields(ingredient_id=row.ingredient_id, amount=row.amount))
        return lines

    async def _insert_lines(self, household_id: str, recipe_id: UUID, lines: Sequence[RecipeLineFields]) -> None:
        """Insert the lines in order. An ingredient deleted since the service checked is UnknownIngredientError."""
        values = [
            {
                "recipe_id": recipe_id,
                "household_id": household_id,
                "position": position,
                "ingredient_id": line.ingredient_id,
                "amount": line.amount,
            }
            for position, line in enumerate(lines)
        ]
        try:
            async with self._session.begin_nested():
                await self._session.execute(insert(RecipeLine), values)
        except IntegrityError as exc:
            if is_violation(exc, FOREIGN_KEY_VIOLATION, LINE_INGREDIENT_KEY):
                raise UnknownIngredientError from exc
            raise
