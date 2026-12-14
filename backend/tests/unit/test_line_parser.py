"""Reading ingredient lines: every line of the saved pages (ICA, Köket, Arla), then each format the ticket names."""

from pathlib import Path

import pytest

from app.generated.models import BaseUnit, ReadUnit
from app.line_parser import parse_line
from app.recipe_reader import is_heading_line, read_recipe

PAGES = Path(__file__).resolve().parents[1] / "fixtures" / "recipe_pages"
G, ML, PIECES = BaseUnit.G, BaseUnit.ML, BaseUnit.PIECES

# text -> (name, quantity, unit, approximate, measured amount, measured unit)
ICA_LINES = {
    "500 g falukorv": ("falukorv", 500, ReadUnit.G, False, 500, G),
    "1 gul lök": ("gul lök", 1, ReadUnit.PIECES, False, 1, PIECES),
    "2 msk smör": ("smör", 2, ReadUnit.MSK, False, 30, ML),
    "1 msk tomatpuré": ("tomatpuré", 1, ReadUnit.MSK, False, 15, ML),
    "1 förp krossade tomater (à 400 g)": ("krossade tomater", 1, ReadUnit.PACK, False, 400, G),
    "2 dl matlagningsgrädde": ("matlagningsgrädde", 2, ReadUnit.DL, False, 200, ML),
    "1/2 tsk salt": ("salt", 0.5, ReadUnit.TSK, False, 2.5, ML),
    "1 krm svartpeppar": ("svartpeppar", 1, ReadUnit.KRM, False, 1, ML),
    "4 port ris": ("ris", 4, ReadUnit.PORTION, False, 4, PIECES),
    "ca 600 - 700 g potatis": ("potatis", 700, ReadUnit.G, True, 700, G),
    "250 g gröna ärtor eller 150 g sockerärtor": ("gröna ärtor", 250, ReadUnit.G, False, 250, G),
    "1 dl hackad persilja, finhackad": ("hackad persilja", 1, ReadUnit.DL, False, 100, ML),
}
KOKET_LINES = {
    "450 g lasagneplattor": ("lasagneplattor", 450, ReadUnit.G, False, 450, G),
    "salt": ("salt", None, None, False, None, None),
    "1 msk olivolja": ("olivolja", 1, ReadUnit.MSK, False, 15, ML),
    "450 g ricotta": ("ricotta", 450, ReadUnit.G, False, 450, G),
    "450 g mozzarellaost": ("mozzarellaost", 450, ReadUnit.G, False, 450, G),
    "65 g parmesanost, riven (+ extra till servering)": ("parmesanost", 65, ReadUnit.G, False, 65, G),
    "80 ml pesto": ("pesto", 80, ReadUnit.ML, False, 80, ML),
    "svartpeppar": ("svartpeppar", None, None, False, None, None),
    "700-900 g blandfärs (ekologisk, från Gårdssällskapet)": ("blandfärs", 900, ReadUnit.G, False, 900, G),
    "4 klyftor vitlök, pressade eller finhackade": ("vitlök", 4, ReadUnit.CLOVE, False, 4, PIECES),
    "1 tsk torkad basilika": ("torkad basilika", 1, ReadUnit.TSK, False, 5, ML),
    "1 tsk torkad oregano": ("torkad oregano", 1, ReadUnit.TSK, False, 5, ML),
    "3 burkar tomatsås": ("tomatsås", 3, ReadUnit.CAN, False, None, None),
    "1-2 morötter, finriven": ("morötter", 2, ReadUnit.PIECES, False, 2, PIECES),
    "140 g babyspenat": ("babyspenat", 140, ReadUnit.G, False, 140, G),
    "1 burk grillad inlagd paprika, hackad": ("grillad inlagd paprika", 1, ReadUnit.CAN, False, None, None),
    "färsk basilika (till garnering)": ("färsk basilika", None, None, False, None, None),
    "ev chiliflakes (till garnering)": ("chiliflakes", None, None, True, None, None),
}
ARLA_LINES = {
    "400 g Falukorv": ("Falukorv", 400, ReadUnit.G, False, 400, G),
    "½ dl Senap": ("Senap", 0.5, ReadUnit.DL, False, 50, ML),
    "2 dl Arla Köket® Riven ost gratäng": ("Riven ost gratäng", 2, ReadUnit.DL, False, 200, ML),
    "250 g Körsbärstomater": ("Körsbärstomater", 250, ReadUnit.G, False, 250, G),
    "½ dl Hackad färsk körvel": ("Hackad färsk körvel", 0.5, ReadUnit.DL, False, 50, ML),
    "1 kg Potatis": ("Potatis", 1, ReadUnit.KG, False, 1000, G),
    "2½ dl Arla Ko® Standardmjölk": ("Standardmjölk", 2.5, ReadUnit.DL, False, 250, ML),
    "25 g Svenskt Smör från Arla®": ("Smör", 25, ReadUnit.G, False, 25, G),
    "1 tsk Salt": ("Salt", 1, ReadUnit.TSK, False, 5, ML),
    "1 krm Peppar": ("Peppar", 1, ReadUnit.KRM, False, 1, ML),
    "1 Röd paprika": ("Röd paprika", 1, ReadUnit.PIECES, False, 1, PIECES),
    "1 Gurka": ("Gurka", 1, ReadUnit.PIECES, False, 1, PIECES),
    "250 g Cocktailtomater": ("Cocktailtomater", 250, ReadUnit.G, False, 250, G),
    "70 g Rucola": ("Rucola", 70, ReadUnit.G, False, 70, G),
    "½ msk Vinäger": ("Vinäger", 0.5, ReadUnit.MSK, False, 7.5, ML),
}
PAGE_LINES = {
    "ica": ("https://www.ica.se/recept/korvstroganoff-med-ris-533512/", ICA_LINES),
    "koket": ("https://www.koket.se/hostens-godaste-lasagne", KOKET_LINES),
    "arla": ("https://www.arla.se/recept/falukorv-i-ugn/", ARLA_LINES),
}


def _read(text: str):
    parsed = parse_line(text)
    measured = None if parsed.measured_amount is None else (parsed.measured_amount, parsed.measured_unit)
    return parsed.name, parsed.quantity, parsed.unit, parsed.approximate, measured


def _expected(row):
    name, quantity, unit, approximate, amount, kind = row
    return name, quantity, unit, approximate, None if amount is None else (amount, kind)


@pytest.mark.parametrize("page", PAGE_LINES)
def test_every_line_of_a_saved_page_is_read(page):
    url, expected = PAGE_LINES[page]
    recipe = read_recipe((PAGES / f"{page}.html").read_text(encoding="utf-8"), url)
    texts = [line.text for line in recipe.lines if not line.heading]

    # The table is the page's lines, so a changed page or library is noticed here before the parser is blamed.
    assert texts == list(expected)
    for text in texts:
        assert _read(text) == _expected(expected[text]), text


@pytest.mark.parametrize(
    ("text", "quantity"),
    [
        ("1/2 tsk salt", 0.5),
        ("2 1/2 dl vatten", 2.5),
        ("½ dl mjölk", 0.5),
        ("2½ dl mjölk", 2.5),
        ("2 ½ dl mjölk", 2.5),
        ("¼ tsk kanel", 0.25),
        ("0,5 dl mjölk", 0.5),
        ("1,5 dl mjölk", 1.5),
        ("1.5 dl mjölk", 1.5),
        ("1/3 dl mjölk", 0.3333),
        ("1 000 g mjöl", 1000),
        ("500g mjöl", 500),
        ("2dl mjölk", 2),
    ],
)
def test_quantities_fractions_and_decimals(text, quantity):
    assert parse_line(text).quantity == quantity


@pytest.mark.parametrize(
    ("text", "quantity", "unit"),
    [
        ("700-900 g blandfärs", 900, ReadUnit.G),
        ("700 - 900 g blandfärs", 900, ReadUnit.G),
        ("700–900 g blandfärs", 900, ReadUnit.G),
        ("1-2 msk smör", 2, ReadUnit.MSK),
        ("1/2-1 tsk salt", 1, ReadUnit.TSK),
        ("0,5-1 dl grädde", 1, ReadUnit.DL),
        ("3-4 klyftor vitlök", 4, ReadUnit.CLOVE),
    ],
)
def test_a_range_is_its_upper_value(text, quantity, unit):
    parsed = parse_line(text)
    assert (parsed.quantity, parsed.unit) == (quantity, unit)


@pytest.mark.parametrize("text", ["ca 2 dl grädde", "ca. 2 dl grädde", "cirka 2 dl grädde", "ev 2 dl grädde"])
def test_approximations_are_marked_and_removed(text):
    parsed = parse_line(text)
    assert (parsed.approximate, parsed.name, parsed.quantity) == (True, "grädde", 2)


@pytest.mark.parametrize("text", ["salt", "olivolja (till stekning)", "salt efter smak", "smör till stekning"])
def test_a_line_with_no_quantity_has_none(text):
    parsed = parse_line(text)
    assert parsed.quantity is None and parsed.unit is None and parsed.measured_amount is None


def test_the_name_loses_the_note_after_the_quantity_check():
    assert parse_line("olivolja (till stekning)").name == "olivolja"
    assert parse_line("salt efter smak").name == "salt"
    assert parse_line("smör till stekning").name == "smör"


@pytest.mark.parametrize(
    ("text", "unit", "measured"),
    [
        ("200 g mjöl", ReadUnit.G, (200, G)),
        ("2 kg mjöl", ReadUnit.KG, (2000, G)),
        ("200 ml mjölk", ReadUnit.ML, (200, ML)),
        ("2 dl mjölk", ReadUnit.DL, (200, ML)),
        ("1,5 l mjölk", ReadUnit.L, (1500, ML)),
        ("3 cl vodka", ReadUnit.ML, (30, ML)),
        ("2 krm kanel", ReadUnit.KRM, (2, ML)),
        ("2 tsk kanel", ReadUnit.TSK, (10, ML)),
        ("2 msk smör", ReadUnit.MSK, (30, ML)),
        ("3 st ägg", ReadUnit.PIECES, (3, PIECES)),
        ("3 ägg", ReadUnit.PIECES, (3, PIECES)),
        ("2 gula lökar", ReadUnit.PIECES, (2, PIECES)),
        ("3 klyftor vitlök", ReadUnit.CLOVE, (3, PIECES)),
        ("1 kruka basilika", ReadUnit.POT, (1, PIECES)),
        ("2 tärningar kalvfond", ReadUnit.CUBE, (2, PIECES)),
        ("4 port ris", ReadUnit.PORTION, (4, PIECES)),
        ("3 matskedar socker", ReadUnit.MSK, (45, ML)),
    ],
)
def test_units_and_their_amount_in_a_base_unit(text, unit, measured):
    parsed = parse_line(text)
    assert parsed.unit == unit
    assert (parsed.measured_amount, parsed.measured_unit) == measured


@pytest.mark.parametrize(
    ("text", "name", "measured"),
    [
        ("1 förp krossade tomater (à 400 g)", "krossade tomater", (400, G)),
        ("2 förp krossade tomater [à 400 g]", "krossade tomater", (800, G)),
        ("2 burkar kokosmjölk (à 4 dl)", "kokosmjölk", (800, ML)),
        ("2 burkar kokosmjölk (à 400 ml)", "kokosmjölk", (800, ML)),
        ("1 förp tofu (à 0,4 kg)", "tofu", (400, G)),
        ("1 burk (400 g) kikärter", "kikärter", (400, G)),
        ("2 förp à 125 g mozzarella", "mozzarella", (250, G)),
        ("3 burkar tomatsås", "tomatsås", None),
        ("2 burkar majs", "majs", None),
        ("1 förp bacon", "bacon", None),
    ],
)
def test_pack_sizes_turn_packs_into_grams_or_millilitres(text, name, measured):
    parsed = parse_line(text)
    assert parsed.name == name
    got = None if parsed.measured_amount is None else (parsed.measured_amount, parsed.measured_unit)
    assert got == measured


def test_a_pack_size_is_ignored_on_other_units():
    parsed = parse_line("2 st kikärter (à 400 g)")
    assert (parsed.unit, parsed.measured_amount, parsed.measured_unit, parsed.name) == (
        ReadUnit.PIECES,
        2,
        PIECES,
        "kikärter",
    )


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("1 dl hackad persilja, finhackad", "hackad persilja"),
        ("2 gula lökar, finhackade", "gula lökar"),
        ("1 gul lök (utan kärnor)", "gul lök"),
        ("1 gul lök [ekologisk]", "gul lök"),
        ("250 g gröna ärtor eller 150 g sockerärtor", "gröna ärtor"),
        ("2 dl grädde el. mjölk", "grädde"),
        ("2 dl Arla Köket® Riven ost gratäng", "Riven ost gratäng"),
        ("2 dl vispgrädde Arla®", "vispgrädde"),
        ("1 Pomi® passerade tomater", "passerade tomater"),
        ("1 dl Findus™ ärtor", "ärtor"),
        ("200 g ekologisk spenat", "spenat"),
        ("1 dl mjölk, gärna mellan", "mjölk"),
        ("0,5 dl mjölk", "mjölk"),
    ],
)
def test_notes_alternatives_and_brands_are_removed_from_the_name(text, name):
    assert parse_line(text).name == name


def test_a_decimal_comma_is_not_a_note():
    assert parse_line("1,5 dl grädde").name == "grädde"


def test_count_words_that_are_not_units_are_not_the_name_and_have_no_amount():
    parsed = parse_line("1 knippe persilja")
    assert (parsed.name, parsed.quantity, parsed.unit, parsed.measured_amount) == ("persilja", 1, None, None)


def test_an_amount_over_the_limit_has_no_measure():
    parsed = parse_line("200 kg mjöl")
    assert parsed.quantity == 200 and parsed.measured_amount is None


def test_a_line_with_nothing_but_a_quantity_keeps_its_text_as_the_name():
    assert parse_line("2 dl").name == "2 dl"


def test_every_line_ends_in_a_non_empty_name():
    for text in ("(à 400 g)", "ca", ", finhackad", "0 g salt", "1/0 dl salt"):
        assert parse_line(text).name


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("salt och peppar", "salt och peppar"),
        ("Salt och svartpeppar", "Salt och svartpeppar"),
        ("salt, peppar", "salt, peppar"),
        ("1 tsk salt samt peppar", "salt samt peppar"),
        ("salt och peppar efter smak", "salt och peppar"),
        ("1 msk smör, olja", "smör, olja"),
    ],
)
def test_a_line_naming_several_ingredients_keeps_all_of_them_in_the_name(text, name):
    parsed = parse_line(text)
    assert parsed.several is True and parsed.name == name


@pytest.mark.parametrize(
    "text",
    [
        "1 gul lök, finhackad",
        "4 klyftor vitlök, pressade",
        "65 g parmesanost, riven",
        "2 dl mjölk, gärna mellan",
        "1 dl persilja, hackad eller fryst",
        "1 sallad, hackad",
        "1 dl grädde, ca 40 grader",
    ],
)
def test_a_note_after_a_comma_is_not_another_ingredient(text):
    assert parse_line(text).several is False


@pytest.mark.parametrize("word", ["liten", "litet", "lite", "stor", "stora", "små", "mellanstor", "medelstora"])
def test_a_size_word_is_a_count_with_no_unit_and_not_part_of_the_name(word):
    parsed = parse_line(f"2 {word} gula lökar")

    assert (parsed.name, parsed.quantity, parsed.unit) == ("gula lökar", 2, ReadUnit.PIECES)
    assert (parsed.measured_amount, parsed.measured_unit) == (2, PIECES)


def test_a_size_word_before_a_pack_keeps_the_pack_size():
    parsed = parse_line("1 liten burk (400 g) tomater")

    assert (parsed.name, parsed.unit) == ("tomater", ReadUnit.CAN)
    assert (parsed.measured_amount, parsed.measured_unit) == (400, G)


def test_lite_with_no_quantity_is_dropped_from_the_name():
    parsed = parse_line("lite salt")
    assert (parsed.name, parsed.quantity, parsed.unit) == ("salt", None, None)


def test_a_trailing_size_is_the_pack_size_when_the_line_gives_none():
    parsed = parse_line("1 burk kokosmjölk 400 ml")

    assert parsed.name == "kokosmjölk"
    assert (parsed.measured_amount, parsed.measured_unit) == (400, ML)


def test_a_trailing_size_is_dropped_when_it_is_not_a_pack_size():
    parsed = parse_line("2 dl kokosmjölk 400 ml")  # the line's own amount stays
    assert parsed.name == "kokosmjölk" and (parsed.measured_amount, parsed.measured_unit) == (200, ML)

    parsed = parse_line("1 burk kokosmjölk (à 4 dl) 400 ml")  # the line's pack size wins
    assert (parsed.measured_amount, parsed.measured_unit) == (400, ML)
    assert parse_line("1 burk majs 300 g (à 200 g)").measured_amount == 200


@pytest.mark.parametrize(
    ("text", "name"),
    [("2 dl matlagningsgrädde 15%", "matlagningsgrädde"), ("2 dl grädde 15 %", "grädde"), ("3 dl mjölk 1,5%", "mjölk")],
)
def test_a_percentage_is_dropped_from_the_name(text, name):
    assert parse_line(text).name == name


@pytest.mark.parametrize(
    ("text", "name", "unit", "measured"),
    [
        ("en nypa salt", "salt", None, None),
        ("en klick senap", "senap", None, None),
        ("ett par skivor bacon", "ett par skivor bacon", None, None),
        ("ett paket pasta (500 g)", "pasta", ReadUnit.PACK, (500, G)),
        ("en burk tomater (400 g)", "tomater", ReadUnit.CAN, (400, G)),
        ("en gul lök", "en gul lök", None, None),
    ],
)
def test_en_and_ett_before_a_unit_or_count_word_is_one(text, name, unit, measured):
    parsed = parse_line(text)

    assert (parsed.name, parsed.unit) == (name, unit)
    assert (None if parsed.measured_amount is None else (parsed.measured_amount, parsed.measured_unit)) == measured
    assert parsed.quantity == (1 if name != text else None)


@pytest.mark.parametrize(
    ("text", "quantity"),
    [("1 / 2 dl mjölk", 0.5), ("1/ 2 dl mjölk", 0.5), ("2 1 / 2 dl mjölk", 2.5), ("1 /2 tsk salt", 0.5)],
)
def test_spaces_around_the_slash_of_a_fraction_are_allowed(text, quantity):
    parsed = parse_line(text)
    assert parsed.quantity == quantity and parsed.name in ("mjölk", "salt")


@pytest.mark.parametrize(
    ("text", "heading"),
    [
        ("Sås:", True),
        ("Till såsen:", True),
        ("Till 4 portioner:", True),
        ("Till 2 personer:", True),
        ("Servering", True),
        ("Till servering", True),
        ("Till 4 personer", False),  # no colon and not a heading word
        ("1 dl mjölk:", False),  # starts with a quantity
        ("ca 2 dl mjölk:", False),
        ("½ dl mjölk:", False),
        ("salt", False),
    ],
)
def test_a_heading_is_a_line_with_no_leading_quantity_that_ends_in_a_colon_or_is_a_heading_word(text, heading):
    assert is_heading_line(text) is heading
