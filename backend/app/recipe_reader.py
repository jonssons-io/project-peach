"""Reading a recipe out of a page's HTML with recipe-scrapers (pinned in pyproject.toml). Pure: no network.

The page is fetched by app/page_fetcher.py and handed over as text, so the library never goes online. Its own
fetch is not used: ICA answers 403 to it, and it would skip our address checks. `supported_only=False` lets sites the
library has no scraper for go through its generic schema.org reader.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from recipe_scrapers import scrape_html

logger = logging.getLogger(__name__)

MAX_NAME = 100
MAX_INSTRUCTIONS = 10000
MAX_LINE = 500
MAX_LINES = 200
SERVINGS_RANGE = (1, 20)
MAX_PAGE_SERVINGS = 2**31 - 1
MINUTES_RANGE = (1, 600)

# What a heading line says when the site gives no groups: a line with no quantity and one of these words (Köket's
# "Servering", "Montering", ICA's "Till servering"). A line with no quantity that ends in ":" is a heading too.
HEADING_WORDS = frozenset(
    {
        "servering",
        "till servering",
        "att servera till",
        "tillbehör",
        "garnering",
        "till garnering",
        "topping",
        "toppning",
        "montering",
        "marinad",
        "till marinaden",
        "sås",
        "räksås",
        "dressing",
        "till dressingen",
        "fyllning",
        "till fyllningen",
        "glasyr",
        "duchessemos",
    }
)
_STARTS_WITH_QUANTITY = re.compile(r"(?:(?:ca|cirka|ev)\.?\s*)?[\d¼½¾⅓⅔⅛]", re.IGNORECASE)


class NoRecipeFound(Exception):
    """The page has no recipe the library can read."""


@dataclass(frozen=True)
class ReadLine:
    text: str
    heading: bool


@dataclass(frozen=True)
class ReadRecipe:
    name: str | None
    servings: int | None
    page_servings: int | None
    cooking_minutes: int | None
    instructions: str | None
    lines: list[ReadLine]


def read_recipe(html: str, url: str) -> ReadRecipe:
    """The recipe on the page, or NoRecipeFound. A missing title, servings, time or method is None, not an error."""
    try:
        scraper = scrape_html(html, url, supported_only=False)
    except Exception as exc:  # the library raises its own (NoSchemaFoundInWildMode) and bs4's, lxml's and json's
        logger.info("recipe-scrapers found no recipe | %s", type(exc).__name__)
        raise NoRecipeFound from None
    lines = _lines(scraper)
    if not lines:
        raise NoRecipeFound
    page_servings = _page_servings(_field(scraper.yields))
    return ReadRecipe(
        name=_name(_field(scraper.title)),
        servings=_servings(page_servings),
        page_servings=page_servings,
        cooking_minutes=_minutes(_field(scraper.total_time)),
        instructions=_instructions(scraper),
        lines=lines,
    )


def _field(getter):
    """A field of the scraper, or None when the site doesn't give it (the library raises) or it is malformed."""
    try:
        return getter()
    except Exception:  # noqa: BLE001 - a missing field is normal, and any parse error of one field must not fail the rest
        return None


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _name(title: object) -> str | None:
    if not isinstance(title, str):
        return None
    return _clean(title)[:MAX_NAME].rstrip() or None


def _page_servings(text: object) -> int | None:
    """The number in the library's `"4 servings"` (a range such as 4-6 gives its upper value), with no upper limit
    but the contract's int32."""
    match = re.search(r"\d+", text) if isinstance(text, str) else None
    if match is None:
        return None
    value = int(match.group())
    return value if 1 <= value <= MAX_PAGE_SERVINGS else None


def _servings(page_servings: int | None) -> int | None:
    """The page's servings if a recipe can hold them."""
    if page_servings is None or not SERVINGS_RANGE[0] <= page_servings <= SERVINGS_RANGE[1]:
        return None
    return page_servings


def _minutes(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    minutes = round(value)
    return minutes if MINUTES_RANGE[0] <= minutes <= MINUTES_RANGE[1] else None


def _instructions(scraper) -> str | None:
    steps = _field(scraper.instructions_list)
    if not steps:
        text = _field(scraper.instructions)
        steps = text.splitlines() if isinstance(text, str) else []
    kept: list[str] = []
    size = 0
    for step in steps:
        step = _clean(step) if isinstance(step, str) else ""
        if not step:
            continue
        if size + len(step) + (1 if kept else 0) > MAX_INSTRUCTIONS:
            break  # cut after a whole step
        kept.append(step)
        size += len(step) + (1 if len(kept) > 1 else 0)
    return "\n".join(kept) or None


def _lines(scraper) -> list[ReadLine]:
    """Ingredient lines in page order. Groups the site gives (Arla) become headings; otherwise headings are guessed."""
    groups = _field(scraper.ingredient_groups) or []
    grouped = [(g.purpose, list(g.ingredients)) for g in groups]
    lines: list[ReadLine] = []
    if any(purpose for purpose, _ in grouped):
        for purpose, ingredients in grouped:
            if purpose and _clean(purpose):
                lines.append(ReadLine(_heading_text(purpose), True))
            lines.extend(_line(text) for text in ingredients)
    else:
        ingredients = _field(scraper.ingredients) or [t for _, items in grouped for t in items]
        lines.extend(_line(text) for text in ingredients)
    # A heading left last (or alone) has nothing under it.
    result = [line for line in lines if line.text]
    return result[:MAX_LINES]


def _heading_text(text: str) -> str:
    return _clean(text).rstrip(":").rstrip()[:MAX_LINE]


def _line(text: object) -> ReadLine:
    cleaned = _clean(text) if isinstance(text, str) else ""
    if is_heading_line(cleaned):
        return ReadLine(_heading_text(cleaned), True)
    return ReadLine(cleaned[:MAX_LINE].rstrip(), False)


def is_heading_line(text: str) -> bool:
    """A line that doesn't start with a quantity and ends in ":" or is a known heading word, in the sense of the import
    contract (`Sås:`, `Till 4 portioner:`, `Servering`)."""
    if not text or _STARTS_WITH_QUANTITY.match(text):
        return False
    return text.endswith(":") or text.lower().rstrip(":").strip() in HEADING_WORDS
