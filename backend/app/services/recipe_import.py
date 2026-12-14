"""Recipe import: fetch a recipe page and answer a draft to review. Saves nothing."""

from __future__ import annotations

import asyncio
import logging
from typing import Protocol

from app.generated.models import ProblemCode, RecipeDraft
from app.page_fetcher import LinkNotAllowed, PageFetchError
from app.problems import ProblemError
from app.recipe_reader import NoRecipeFound, read_recipe
from app.services.ingredient_lines import IngredientLineService

logger = logging.getLogger(__name__)

READ_SECONDS = 5.0


class PageFetcherProtocol(Protocol):
    async def fetch(self, url: str) -> str: ...


def _unreadable(detail: str, code: ProblemCode) -> ProblemError:
    return ProblemError(422, detail, code)


class RecipeImportService:
    def __init__(
        self, fetcher: PageFetcherProtocol, lines: IngredientLineService, *, read_seconds: float | None = None
    ) -> None:
        self._fetcher = fetcher
        self._lines = lines
        self._read_seconds = read_seconds or READ_SECONDS

    async def import_url(self, household_id: str, url: str) -> RecipeDraft:
        """The recipe on the page at `url`. 422 with a code when the link isn't allowed, the page can't be fetched, or
        it has no recipe. A draft's lines are never empty."""
        try:
            html = await self._fetcher.fetch(url)
        except LinkNotAllowed as exc:
            raise _unreadable(exc.detail, ProblemCode.LINK_NOT_ALLOWED) from None
        except PageFetchError as exc:
            raise _unreadable(exc.detail, ProblemCode.PAGE_NOT_READABLE) from None
        try:
            # Parsing a few MB of HTML takes a moment, so it runs in a thread, and the answer doesn't wait longer than
            # READ_SECONDS for it. With the fetch's 10 s the request is bounded at about 15 s, as the contract says.
            recipe = await asyncio.wait_for(asyncio.to_thread(read_recipe, html, url), self._read_seconds)
        except TimeoutError:
            raise _unreadable("The page took too long to read.", ProblemCode.PAGE_NOT_READABLE) from None
        except NoRecipeFound:
            raise _unreadable("The page has no recipe that can be read.", ProblemCode.NO_RECIPE_ON_PAGE) from None
        return RecipeDraft(
            name=recipe.name,
            servings=recipe.servings,
            pageServings=recipe.page_servings,
            cookingMinutes=recipe.cooking_minutes,
            instructions=recipe.instructions,
            sourceUrl=url,
            lines=await self._lines.draft_lines(household_id, recipe.lines),
        )
