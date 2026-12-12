"""Recipe repository — concrete implementation (007-recipes)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Recipe, RecipeLine
from app.repositories.names import FOREIGN_KEY_VIOLATION, SORT_COLLATION, execute_unique, is_violation
from app.repositories.protocols import (
    InUseError,
    RecipeFields,
    RecipeLineFields,
    RecipeSummary,
    StoredRecipe,
    UnknownIngredientError,
)

NAME_INDEX = "recipes_household_name_key"
LINE_INGREDIENT_KEY = "recipe_lines_ingredient_fkey"
# The foreign keys of the household's rows that use a recipe, which break when it is deleted. The recipe's own lines
# go with it (ON DELETE CASCADE), so they aren't here.
USED_BY_KEYS = ("freezer_meals_recipe_fkey",)

_COLUMNS = (
    Recipe.id,
    Recipe.name,
    Recipe.servings,
    Recipe.cooking_minutes,
    Recipe.instructions,
    Recipe.source_url,
)


def _stored(row, lines: Sequence[RecipeLineFields]) -> StoredRecipe:
    return StoredRecipe(
        id=row.id,
        name=row.name,
        servings=row.servings,
        cooking_minutes=row.cooking_minutes,
        lines=tuple(lines),
        instructions=row.instructions,
        source_url=row.source_url,
    )


def _recipe_values(fields: RecipeFields) -> dict:
    return {
        "name": fields.name,
        "servings": fields.servings,
        "cooking_minutes": fields.cooking_minutes,
        "instructions": fields.instructions,
        "source_url": fields.source_url,
    }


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
        lines = await self._lines(household_id, [row.id for row in rows])
        return [_stored(row, lines[row.id]) for row in rows]

    async def get(self, household_id: str, recipe_id: UUID) -> StoredRecipe | None:
        result = await self._session.execute(
            select(*_COLUMNS).where(Recipe.id == recipe_id, Recipe.household_id == household_id)
        )
        row = result.one_or_none()
        if row is None:
            return None
        return _stored(row, (await self._lines(household_id, [recipe_id]))[recipe_id])

    async def create(self, household_id: str, fields: RecipeFields) -> StoredRecipe:
        stmt = insert(Recipe).values(household_id=household_id, **_recipe_values(fields)).returning(*_COLUMNS)
        row = await execute_unique(self._session, stmt, NAME_INDEX)
        await self._insert_lines(household_id, row.id, fields.lines)
        return _stored(row, fields.lines)

    async def update(self, household_id: str, recipe_id: UUID, fields: RecipeFields) -> StoredRecipe | None:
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
        return _stored(row, fields.lines)

    async def get_locked(self, household_id: str, recipe_id: UUID) -> RecipeSummary | None:
        result = await self._session.execute(
            select(Recipe.id, Recipe.name)
            .where(Recipe.id == recipe_id, Recipe.household_id == household_id)
            .with_for_update(read=True)
        )
        row = result.one_or_none()
        return None if row is None else RecipeSummary(id=row.id, name=row.name)

    async def delete(self, household_id: str, recipe_id: UUID) -> bool:
        # The recipe's lines go with it (ON DELETE CASCADE). The foreign keys decide whether something else uses it, so
        # a ready-made meal saved at the same moment still gives InUseError rather than a 500. The savepoint keeps the
        # request's transaction usable for the 409's detail.
        stmt = delete(Recipe).where(Recipe.id == recipe_id, Recipe.household_id == household_id).returning(Recipe.id)
        try:
            async with self._session.begin_nested():
                row = (await self._session.execute(stmt)).one_or_none()
        except IntegrityError as exc:
            if any(is_violation(exc, FOREIGN_KEY_VIOLATION, key) for key in USED_BY_KEYS):
                raise InUseError from exc
            raise
        return row is not None

    async def names_using_ingredient(self, household_id: str, ingredient_id: UUID) -> list[str]:
        result = await self._session.execute(
            select(Recipe.name)
            .join(RecipeLine, (RecipeLine.recipe_id == Recipe.id) & (RecipeLine.household_id == Recipe.household_id))
            .where(Recipe.household_id == household_id, RecipeLine.ingredient_id == ingredient_id)
            .order_by(Recipe.name.collate(SORT_COLLATION), Recipe.id)
        )
        return list(result.scalars())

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
