"""Recipe repository — concrete implementation (007-recipes, 010-recipe-tags-and-main-protein, 011-recipe-sides,
036-several-sides)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import groupby
from uuid import UUID

from sqlalchemy import delete, func, insert, null, select, true, union_all, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Ingredient, Recipe, RecipeLine, RecipeSide, RecipeSpecialTag
from app.repositories.names import (
    FOREIGN_KEY_VIOLATION,
    SORT_COLLATION,
    UNIQUE_VIOLATION,
    execute_unique,
    is_violation,
)
from app.repositories.protocols import (
    DuplicateTagError,
    IngredientSideFields,
    InUseError,
    LockedRecipe,
    MainSide,
    PreferredSideFields,
    RecipeContents,
    RecipeFields,
    RecipeLineFields,
    RecipeSideFields,
    StoredRecipe,
    UnknownIngredientError,
    UnknownSideError,
)

NAME_INDEX = "recipes_household_name_key"
LINE_INGREDIENT_KEY = "recipe_lines_ingredient_fkey"
TAG_INDEX = "recipe_special_tags_recipe_tag_key"
TAG_COLLATION = "swedish_ci"
SIDE_INGREDIENT_KEY = "recipe_sides_ingredient_fkey"
SIDE_RECIPE_KEY = "recipe_sides_side_recipe_fkey"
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
    Recipe.leftover_friendly,
    Recipe.freezable,
    Recipe.emoji,
    Recipe.favourite,
    Recipe.is_side,
)


@dataclass
class _Children:
    """A recipe's lines, tags and sides as stored, and which of the lines' ingredients are proteins now."""

    lines: list[RecipeLineFields] = field(default_factory=list)
    main_protein_ingredient_id: UUID | None = None
    protein_ingredient_ids: list[UUID] = field(default_factory=list)
    special_tags: list[str] = field(default_factory=list)
    sides: list[MainSide] = field(default_factory=list)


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
        favourite=row.favourite,
        protein_ingredient_ids=tuple(children.protein_ingredient_ids),
        is_side=row.is_side,
        sides=tuple(children.sides),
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
        "favourite": fields.favourite,
        "is_side": fields.is_side,
    }


def side_columns(side: PreferredSideFields) -> dict:
    """The columns that say which side a row is, in recipe_sides and plan_day_sides."""
    match side:
        case IngredientSideFields(ingredient_id=ingredient_id):
            return {"ingredient_id": ingredient_id, "side_recipe_id": None}
        case RecipeSideFields(recipe_id=recipe_id):
            return {"ingredient_id": None, "side_recipe_id": recipe_id}


def side_of(ingredient_id: UUID | None, side_recipe_id: UUID | None) -> PreferredSideFields:
    """The side a row of recipe_sides or plan_day_sides is."""
    if ingredient_id is not None:
        return IngredientSideFields(ingredient_id=ingredient_id)
    return RecipeSideFields(recipe_id=side_recipe_id)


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

    async def get_locked(self, household_id: str, recipe_id: UUID, *, for_change: bool) -> LockedRecipe | None:
        stmt = (
            select(Recipe.id, Recipe.name, Recipe.is_side, Recipe.freezable, Recipe.favourite)
            .where(Recipe.id == recipe_id, Recipe.household_id == household_id)
            .with_for_update(read=not for_change)
        )
        row = (await self._session.execute(stmt)).one_or_none()
        return (
            None
            if row is None
            else LockedRecipe(
                id=row.id, name=row.name, is_side=row.is_side, freezable=row.freezable, favourite=row.favourite
            )
        )

    async def create(self, household_id: str, fields: RecipeFields) -> StoredRecipe:
        stmt = insert(Recipe).values(household_id=household_id, **_recipe_values(fields)).returning(*_COLUMNS)
        row = await execute_unique(self._session, stmt, NAME_INDEX)
        await self._insert_children(household_id, row.id, fields)
        return _stored(row, (await self._children(household_id, [row.id]))[row.id])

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
        await self._session.execute(
            delete(RecipeSpecialTag).where(
                RecipeSpecialTag.recipe_id == recipe_id, RecipeSpecialTag.household_id == household_id
            )
        )
        await self._insert_children(household_id, recipe_id, fields)
        return _stored(row, (await self._children(household_id, [recipe_id]))[recipe_id])

    async def list_for_planning(self, household_id: str) -> list[StoredRecipe]:
        # Mains only: a side is never planned as a dinner on its own. FOR KEY SHARE doesn't block renaming or editing a
        # recipe, only deleting it (get_locked with for_change=True).
        recipes = await self._session.execute(
            select(*_COLUMNS)
            .where(Recipe.household_id == household_id, Recipe.is_side.is_(False))
            .order_by(Recipe.id)
            .with_for_update(read=True, key_share=True)
        )
        rows = recipes.all()
        children = await self._children(household_id, [row.id for row in rows])
        return [_stored(row, children[row.id]) for row in rows]

    async def list_sides_for_planning(self, household_id: str) -> list[StoredRecipe]:
        # Locked as list_for_planning locks the mains, so a side recipe the new plan picks can't be deleted before the
        # plan is saved, which would make the plan day's foreign key fail.
        recipes = await self._session.execute(
            select(*_COLUMNS)
            .where(Recipe.household_id == household_id, Recipe.is_side.is_(True))
            .order_by(Recipe.id)
            .with_for_update(read=True, key_share=True)
        )
        rows = recipes.all()
        children = await self._children(household_id, [row.id for row in rows])
        return [_stored(row, children[row.id]) for row in rows]

    async def delete(self, household_id: str, recipe_id: UUID) -> bool:
        # The recipe's lines, tags and sides go with it, and so does every main's side that is this recipe (ON DELETE
        # CASCADE). Plan days keep their dinner's name, with recipe_id set to null (ON DELETE SET NULL (recipe_id),
        # 014-plans): RecipeService has emptied the days from today on first. A day with this side recipe among its
        # sides loses it (ON DELETE CASCADE, 036-several-sides). The foreign keys decide whether something
        # else uses it, so a ready-made meal saved at the same moment still gives InUseError rather than a 500. The
        # savepoint keeps the request's transaction usable for the 409's detail.
        stmt = delete(Recipe).where(Recipe.id == recipe_id, Recipe.household_id == household_id).returning(Recipe.id)
        try:
            async with self._session.begin_nested():
                row = (await self._session.execute(stmt)).one_or_none()
        except IntegrityError as exc:
            if any(is_violation(exc, FOREIGN_KEY_VIOLATION, key) for key in USED_BY_KEYS):
                raise InUseError from exc
            raise
        return row is not None

    async def has_special_tag(self, household_id: str, tag: str) -> bool:
        # swedish_ci is nondeterministic, so it can compare but not be indexed for this; a household has few tags.
        found = await self._session.scalar(
            select(RecipeSpecialTag.recipe_id)
            .where(RecipeSpecialTag.household_id == household_id, RecipeSpecialTag.tag.collate(TAG_COLLATION) == tag)
            .limit(1)
        )
        return found is not None

    async def list_contents(self, household_id: str) -> list[RecipeContents]:
        # One statement, so the answer is from one moment even when a recipe is saved meanwhile.
        parts = union_all(
            select(
                RecipeLine.recipe_id,
                RecipeLine.ingredient_id,
                null().cast(RecipeSide.side_recipe_id.type).label("side"),
            ).where(RecipeLine.household_id == household_id),
            select(RecipeSide.recipe_id, RecipeSide.ingredient_id, RecipeSide.side_recipe_id).where(
                RecipeSide.household_id == household_id
            ),
        ).subquery()
        result = await self._session.execute(
            select(Recipe.id, Recipe.name, Recipe.is_side, parts.c.ingredient_id, parts.c.side)
            .outerjoin(parts, parts.c.recipe_id == Recipe.id)
            .where(Recipe.household_id == household_id)
            .order_by(Recipe.name.collate(SORT_COLLATION), Recipe.id)
        )
        contents = []
        for (recipe_id, name, is_side), rows in groupby(result, key=lambda row: (row.id, row.name, row.is_side)):
            parts_of_it = list(rows)
            contents.append(
                RecipeContents(
                    id=recipe_id,
                    name=name,
                    is_side=is_side,
                    ingredient_ids=frozenset(row.ingredient_id for row in parts_of_it if row.ingredient_id is not None),
                    side_recipe_ids=frozenset(row.side for row in parts_of_it if row.side is not None),
                )
            )
        return contents

    async def names_using_ingredient(self, household_id: str, ingredient_id: UUID) -> list[str]:
        result = await self._session.execute(
            select(Recipe.name)
            .join(RecipeLine, (RecipeLine.recipe_id == Recipe.id) & (RecipeLine.household_id == Recipe.household_id))
            .where(Recipe.household_id == household_id, RecipeLine.ingredient_id == ingredient_id)
            .order_by(Recipe.name.collate(SORT_COLLATION), Recipe.id)
        )
        return list(result.scalars())

    async def names_with_ingredient_side(
        self, household_id: str, ingredient_id: UUID, *, with_amount: bool = False
    ) -> list[str]:
        result = await self._session.execute(
            select(Recipe.name)
            .join(RecipeSide, (RecipeSide.recipe_id == Recipe.id) & (RecipeSide.household_id == Recipe.household_id))
            .where(
                Recipe.household_id == household_id,
                RecipeSide.ingredient_id == ingredient_id,
                RecipeSide.amount.is_not(None) if with_amount else true(),
            )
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
        sides = await self._session.execute(
            select(
                RecipeSide.recipe_id,
                RecipeSide.ingredient_id,
                RecipeSide.side_recipe_id,
                RecipeSide.always,
                RecipeSide.servings,
                RecipeSide.amount,
            )
            .where(RecipeSide.household_id == household_id, RecipeSide.recipe_id.in_(recipe_ids))
            .order_by(RecipeSide.recipe_id, RecipeSide.position)
        )
        for row in sides:
            children[row.recipe_id].sides.append(
                MainSide(
                    side=side_of(row.ingredient_id, row.side_recipe_id),
                    always=row.always,
                    servings=row.servings,
                    amount=row.amount,
                )
            )
        return children

    async def _insert_children(self, household_id: str, recipe_id: UUID, fields: RecipeFields) -> None:
        """Insert the lines, tags and sides in order.

        An ingredient deleted since the service checked is UnknownIngredientError, and two tags that swedish_ci
        finds equal (where the service's own check didn't) are DuplicateTagError. A side whose ingredient is gone, or
        whose recipe is gone or no longer a side, since the service checked is UnknownSideError.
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
        sides = [
            {
                "recipe_id": recipe_id,
                "household_id": household_id,
                "position": position,
                **side_columns(side.side),
                "always": side.always,
                "servings": side.servings,
                "amount": side.amount,
            }
            for position, side in enumerate(fields.sides)
        ]
        try:
            async with self._session.begin_nested():
                await self._session.execute(insert(RecipeLine), lines)
                if tags:
                    await self._session.execute(insert(RecipeSpecialTag), tags)
                if sides:
                    await self._session.execute(insert(RecipeSide), sides)
        except IntegrityError as exc:
            if is_violation(exc, FOREIGN_KEY_VIOLATION, LINE_INGREDIENT_KEY):
                raise UnknownIngredientError from exc
            if is_violation(exc, UNIQUE_VIOLATION, TAG_INDEX):
                raise DuplicateTagError from exc
            if any(is_violation(exc, FOREIGN_KEY_VIOLATION, key) for key in (SIDE_INGREDIENT_KEY, SIDE_RECIPE_KEY)):
                raise UnknownSideError from exc
            raise
