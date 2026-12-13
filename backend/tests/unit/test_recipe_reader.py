"""Reading the saved pages of tests/fixtures/recipe_pages (ICA, Köket, Arla and Coop), so a site or library change is
noticed. The pages are trimmed to what the library reads; ICA's is hand-made from the #3 spike report (see its
comment)."""

from pathlib import Path

import pytest

from app.recipe_reader import MAX_INSTRUCTIONS, NoRecipeFound, is_heading_line, read_recipe

PAGES = Path(__file__).resolve().parents[1] / "fixtures" / "recipe_pages"
ICA = "https://www.ica.se/recept/korvstroganoff-med-ris-533512/"
KOKET = "https://www.koket.se/hostens-godaste-lasagne"
ARLA = "https://www.arla.se/recept/falukorv-i-ugn/"
COOP = "https://www.coop.se/recept/korv-stroganoff/"


def _read(name: str, url: str):
    return read_recipe((PAGES / f"{name}.html").read_text(encoding="utf-8"), url)


def _recipe_page(ld: str) -> str:
    ld = ld.replace('"@type":"Recipe"', '"@context":"https://schema.org","@type":"Recipe"', 1)
    return f'<html><head><script type="application/ld+json">{ld}</script></head><body></body></html>'


def test_ica_page():
    recipe = _read("ica", ICA)

    assert recipe.name == "Korvstroganoff med ris"
    assert recipe.servings == 4
    assert recipe.cooking_minutes == 30
    assert len(recipe.lines) == 12
    assert not any(line.heading for line in recipe.lines)
    assert recipe.lines[4].text == "1 förp krossade tomater (à 400 g)"
    assert recipe.lines[9].text == "ca 600 - 700 g potatis"
    assert recipe.instructions.splitlines()[1] == "Skär korven och löken i tärningar."


def test_koket_page_keeps_the_heading_word_as_a_heading():
    recipe = _read("koket", KOKET)

    assert (recipe.name, recipe.servings, recipe.cooking_minutes) == ("Höstens godaste lasagne", 8, 60)
    headings = [line.text for line in recipe.lines if line.heading]
    assert headings == ["Servering"]
    texts = [line.text for line in recipe.lines]
    assert texts.index("Servering") == len(texts) - 3
    assert "700-900 g blandfärs (ekologisk, från Gårdssällskapet)" in texts
    assert "salt" in texts and "salt" not in headings
    assert len(recipe.instructions.splitlines()) == 10


def test_arla_page_uses_the_sites_ingredient_groups_as_headings():
    recipe = _read("arla", ARLA)

    assert (recipe.name, recipe.servings, recipe.cooking_minutes) == ("Falukorv i ugn", 4, 35)
    assert [line.text for line in recipe.lines if line.heading] == ["Potatismos", "Sallad"]
    texts = [line.text for line in recipe.lines]
    assert texts[0] == "400 g Falukorv"  # the first group has no heading of its own
    assert texts.index("Potatismos") == 5
    assert "2 dl Arla Köket® Riven ost gratäng" in texts
    assert recipe.instructions.startswith("Sätt ugnen på 225° eller 200° varmluft.")


def test_coop_page_has_no_recipe_data():
    with pytest.raises(NoRecipeFound):
        _read("coop", COOP)


@pytest.mark.parametrize("html", ["", "<html><body><h1>Not a recipe</h1></body></html>", "\x00\x01 not html"])
def test_a_page_that_is_not_a_recipe_is_no_recipe_found(html):
    with pytest.raises(NoRecipeFound):
        read_recipe(html, "https://example.com/")


def test_a_recipe_without_ingredients_is_no_recipe_found():
    with pytest.raises(NoRecipeFound):
        read_recipe(_recipe_page('{"@type":"Recipe","name":"Tomt","recipeYield":"4"}'), "https://example.com/r")


def test_missing_servings_and_time_are_none_not_an_error():
    recipe = read_recipe(
        _recipe_page('{"@type":"Recipe","name":"Pasta","recipeIngredient":["200 g pasta"]}'), "https://example.com/r"
    )

    assert (recipe.name, recipe.servings, recipe.cooking_minutes, recipe.instructions) == ("Pasta", None, None, None)
    assert [line.text for line in recipe.lines] == ["200 g pasta"]


@pytest.mark.parametrize(
    ("recipe_yield", "servings", "page_servings"),
    [
        ("4", 4, 4),
        ("4 portioner", 4, 4),
        ("4-6 portioner", 6, 6),
        ("20", 20, 20),
        ("24 portioner", None, 24),
        ("21", None, 21),
        ("0", None, None),
        ("några", None, None),
        ("99999999999999", None, None),
    ],
)
def test_servings_are_the_librarys_number_when_a_recipe_can_hold_it(recipe_yield, servings, page_servings):
    html = _recipe_page(f'{{"@type":"Recipe","name":"X","recipeYield":"{recipe_yield}","recipeIngredient":["1 st x"]}}')

    recipe = read_recipe(html, "https://example.com/r")

    assert (recipe.servings, recipe.page_servings) == (servings, page_servings)


@pytest.mark.parametrize(("iso", "minutes"), [("PT45M", 45), ("PT1H30M", 90), ("PT10H", 600), ("PT11H", None)])
def test_time_is_total_minutes_within_a_recipes_range(iso, minutes):
    html = _recipe_page(f'{{"@type":"Recipe","name":"X","totalTime":"{iso}","recipeIngredient":["1 st x"]}}')

    assert read_recipe(html, "https://example.com/r").cooking_minutes == minutes


def test_a_long_title_is_cut_and_long_instructions_stop_after_a_whole_step():
    steps = ",".join(f'{{"@type":"HowToStep","text":"Steg {i}: {"x" * 900}"}}' for i in range(20))
    html = _recipe_page(
        f'{{"@type":"Recipe","name":"{"T" * 300}","recipeIngredient":["1 st x"],"recipeInstructions":[{steps}]}}'
    )

    recipe = read_recipe(html, "https://example.com/r")

    assert len(recipe.name) == 100
    assert len(recipe.instructions) <= MAX_INSTRUCTIONS
    assert all(step.startswith("Steg ") and step.endswith("x") for step in recipe.instructions.splitlines())


def test_a_heading_with_nothing_but_a_colon_or_a_quantity_is_not_one():
    assert is_heading_line("Sås:")
    assert is_heading_line("Till servering")
    assert is_heading_line("Servering")
    assert not is_heading_line("salt")
    assert not is_heading_line("olivolja (till stekning)")
    assert not is_heading_line("2 dl sås")
    assert not is_heading_line("1 förp sås:")
    assert not is_heading_line("")


def test_more_than_200_lines_are_cut():
    ingredients = ",".join('"1 st x"' for _ in range(300))

    recipe = read_recipe(
        _recipe_page(f'{{"@type":"Recipe","name":"X","recipeIngredient":[{ingredients}]}}'), "https://e.com/"
    )

    assert len(recipe.lines) == 200


def test_the_library_never_fetches_for_itself():
    """`scrape_me` and `online=True` would make the library fetch (ICA answers 403 to it, and it skips our address
    checks), so only `scrape_html` may be used, and only in app/recipe_reader.py."""
    app = Path(__file__).resolve().parents[2] / "app"
    for source in app.rglob("*.py"):
        if "generated" in source.parts:
            continue
        text = source.read_text(encoding="utf-8")
        assert "scrape_me" not in text, source
        assert "online=True" not in text, source
        if source.name != "recipe_reader.py":
            assert "recipe_scrapers" not in text, source
