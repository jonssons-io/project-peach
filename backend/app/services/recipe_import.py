"""Recipe import: fetch a recipe page and answer a draft to review. Saves nothing."""

from __future__ import annotations

import asyncio
import logging
from typing import Protocol

from app.generated.models import IngredientLineDraft, ProblemCode, RecipeDraft
from app.page_fetcher import LinkNotAllowed, PageFetchError
from app.problems import ProblemError
from app.recipe_reader import NoRecipeFound, ReadLine, read_recipe

logger = logging.getLogger(__name__)


class PageFetcherProtocol(Protocol):
    async def fetch(self, url: str) -> str: ...


def _unreadable(detail: str, code: ProblemCode) -> ProblemError:
    return ProblemError(422, detail, code)


class RecipeImportService:
    def __init__(self, fetcher: PageFetcherProtocol) -> None:
        self._fetcher = fetcher

    async def import_url(self, url: str) -> RecipeDraft:
        """The recipe on the page at `url`. 422 with a code when the link isn't allowed, the page can't be fetched, or
        it has no recipe. A draft's lines are never empty."""
        try:
            html = await self._fetcher.fetch(url)
        except LinkNotAllowed as exc:
            raise _unreadable(exc.detail, ProblemCode.LINK_NOT_ALLOWED) from None
        except PageFetchError as exc:
            raise _unreadable(exc.detail, ProblemCode.PAGE_NOT_READABLE) from None
        try:
            # Parsing a few MB of HTML takes a moment, so it doesn't block the event loop.
            recipe = await asyncio.to_thread(read_recipe, html, url)
        except NoRecipeFound:
            raise _unreadable("The page has no recipe that can be read.", ProblemCode.NO_RECIPE_ON_PAGE) from None
        return RecipeDraft(
            name=recipe.name,
            servings=recipe.servings,
            cookingMinutes=recipe.cooking_minutes,
            instructions=recipe.instructions,
            sourceUrl=url,
            lines=[_draft_line(line) for line in recipe.lines],
        )


def _draft_line(line: ReadLine) -> IngredientLineDraft:
    # TODO(#248): the line parser fills in everything but text and heading. Until then a line that isn't a heading
    # has no amount, so it is flagged.
    return IngredientLineDraft(
        text=line.text,
        heading=line.heading,
        name=None,
        quantity=None,
        unit=None,
        approximate=False,
        measured=None,
        ingredientId=None,
        amount=None,
        flagged=not line.heading,
    )
