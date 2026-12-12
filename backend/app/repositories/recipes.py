"""Recipe repository — concrete implementation (007-recipes, 010-recipe-tags-and-main-protein)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Ingredient, Recipe, RecipeLine, RecipeSpecialTag
from app.repositories.names import (
    FOREIGN_KEY_VIOLATION,
    SORT_COLLATION,
    UNIQUE_VIOLATION,
    execute_unique,
    is_violation,
)
from app.repositories.protocols import (
    DuplicateTagError,
    RecipeFields,
    RecipeLineFields,
    StoredRecipe,
    UnknownIngredientError,
)

NAME_INDEX = "recipes_household_name_key"
LINE_INGREDIENT_KEY = "recipe_lines_ingredient_fkey"
TAG_INDEX = "recipe_special_tags_recipe_tag_key"

_COLUMNS = (
    Recipe.id,
    Recipe.name,
    Recipe.servings,
    Recipe.cooking_minutes,
    Recipe.instructions,
    Recipe.source_url,
    Recipe.leftover_friendly,
    Recipe.freezable,
    Recipe.emoji,
)


@dataclass
class _Children:
    """A recipe's lines and tags as stored, and which of the lines' ingredients are proteins now."""

    lines: list[RecipeLineFields] = field(default_factory=list)
    main_protein_ingredient_id: UUID | None = None
    protein_ingredient_ids: list[UUID] = field(default_factory=list)
    special_tags: list[str] = field(default_factory=list)


def _stored(row, children: _Children) -> StoredRecipe:
    return StoredRecipe(
        id=row.id,
        name=row.name,
        servings=row.servings,
        cooking_minutes=row.cooking_minutes,
        lines=tuple(children.lines),
        instructions=row.instructions,
        source_url=row.source_url,
        leftover_friendly=row.leftover_friendly,
        freezable=row.freezable,
        special_tags=tuple(children.special_tags),
        main_protein_ingredient_id=children.main_protein_ingredient_id,
        emoji=row.emoji,
        protein_ingredient_ids=tuple(children.protein_ingredient_ids),
    )


def _recipe_values(fields: RecipeFields) -> dict:
    return {
        "name": fields.name,
        "servings": fields.servings,
        "cooking_minutes": fields.cooking_minutes,
        "instructions": fields.instructions,
        "source_url": fields.source_url,
        "leftover_friendly": fields.leftover_friendly,
        "freezable": fields.freezable,
        "emoji": fields.emoji,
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
        children = await self._children(household_id, [row.id for row in rows])
        return [_stored(row, children[row.id]) for row in rows]

    async def get(self, household_id: str, recipe_id: UUID) -> StoredRecipe | None:
        result = await self._session.execute(
            select(*_COLUMNS).where(Recipe.id == recipe_id, Recipe.household_id == household_id)
        )
        row = result.one_or_none()
        if row is None:
            return None
        return _stored(row, (await self._children(household_id, [recipe_id]))[recipe_id])

    async def create(self, household_id: str, fields: RecipeFields) -> StoredRecipe:
        stmt = insert(Recipe).values(household_id=household_id, **_recipe_values(fields)).returning(*_COLUMNS)
        row = await execute_unique(self._session, stmt, NAME_INDEX)
        await self._insert_children(household_id, row.id, fields)
        return _stored(row, (await self._children(household_id, [row.id]))[row.id])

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
        await self._session.execute(
            delete(RecipeSpecialTag).where(
                RecipeSpecialTag.recipe_id == recipe_id, RecipeSpecialTag.household_id == household_id
            )
        )
        await self._insert_children(household_id, recipe_id, fields)
        return _stored(row, (await self._children(household_id, [recipe_id]))[recipe_id])

    async def delete(self, household_id: str, recipe_id: UUID) -> bool:
        # The recipe's lines and tags go with it (ON DELETE CASCADE).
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

    async def _children(self, household_id: str, recipe_ids: Sequence[UUID]) -> dict[UUID, _Children]:
        children: dict[UUID, _Children] = defaultdict(_Children)
        if not recipe_ids:
            return children
        lines = await self._session.execute(
            select(
                RecipeLine.recipe_id,
                RecipeLine.ingredient_id,
                RecipeLine.amount,
                RecipeLine.is_main_protein,
                Ingredient.is_protein,
            )
            .join(
                Ingredient,
                (Ingredient.id == RecipeLine.ingredient_id) & (Ingredient.household_id == RecipeLine.household_id),
            )
            .where(RecipeLine.household_id == household_id, RecipeLine.recipe_id.in_(recipe_ids))
            .order_by(RecipeLine.recipe_id, RecipeLine.position)
        )
        for row in lines:
            recipe = children[row.recipe_id]
            recipe.lines.append(RecipeLineFields(ingredient_id=row.ingredient_id, amount=row.amount))
            if row.is_main_protein:
                recipe.main_protein_ingredient_id = row.ingredient_id
            if row.is_protein:
                recipe.protein_ingredient_ids.append(row.ingredient_id)
        tags = await self._session.execute(
            select(RecipeSpecialTag.recipe_id, RecipeSpecialTag.tag)
            .where(RecipeSpecialTag.household_id == household_id, RecipeSpecialTag.recipe_id.in_(recipe_ids))
            .order_by(RecipeSpecialTag.recipe_id, RecipeSpecialTag.position)
        )
        for row in tags:
            children[row.recipe_id].special_tags.append(row.tag)
        return children

    async def _insert_children(self, household_id: str, recipe_id: UUID, fields: RecipeFields) -> None:
        """Insert the lines and tags in order.

        An ingredient deleted since the service checked is UnknownIngredientError, and two tags that swedish_ci
        finds equal (where the service's own check didn't) are DuplicateTagError.
        """
        lines = [
            {
                "recipe_id": recipe_id,
                "household_id": household_id,
                "position": position,
                "ingredient_id": line.ingredient_id,
                "amount": line.amount,
                "is_main_protein": line.ingredient_id == fields.main_protein_ingredient_id,
            }
            for position, line in enumerate(fields.lines)
        ]
        tags = [
            {"recipe_id": recipe_id, "household_id": household_id, "position": position, "tag": tag}
            for position, tag in enumerate(fields.special_tags)
        ]
        try:
            async with self._session.begin_nested():
                await self._session.execute(insert(RecipeLine), lines)
                if tags:
                    await self._session.execute(insert(RecipeSpecialTag), tags)
        except IntegrityError as exc:
            if is_violation(exc, FOREIGN_KEY_VIOLATION, LINE_INGREDIENT_KEY):
                raise UnknownIngredientError from exc
            if is_violation(exc, UNIQUE_VIOLATION, TAG_INDEX):
                raise DuplicateTagError from exc
            raise
