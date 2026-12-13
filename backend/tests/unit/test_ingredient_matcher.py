"""Matching a line's name to the household's ingredients."""

import pytest

from app.ingredient_matcher import IngredientMatcher

HOUSEHOLD = [
    "Crème fraiche",
    "Gul lök",
    "Grädde",
    "Körsbärstomater",
    "Krossade tomater",
    "Lök",
    "Matlagningsgrädde",
    "Mjölk",
    "Morot",
    "Ost",
    "Persilja",
    "Potatis",
    "Röd lök",
    "Salt",
    "Svart peppar",
    "Smör",
    "Ägg",
    "Gröna ärtor",
    "Vitlök",
]


def _match(name: str, household: list[str] = HOUSEHOLD) -> str | None:
    matcher = IngredientMatcher((n, n) for n in household)
    return matcher.match(name)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("gul lök", "Gul lök"),  # case
        ("GUL LÖK", "Gul lök"),
        ("gula lökar", "Gul lök"),  # plural and an inflected adjective
        ("röda lökar", "Röd lök"),
        ("lökar", "Lök"),
        ("potatisen", "Potatis"),  # definite form
        ("ägg", "Ägg"),
        ("morötter", "Morot"),  # a plural that changes its vowel
        ("Creme fraiche", "Crème fraiche"),  # accents
        ("crème fraîche", "Crème fraiche"),
        ("svartpeppar", "Svart peppar"),  # the same letters with a space left out
        ("Svart Peppar", "Svart peppar"),
        ("Gröna ärtor", "Gröna ärtor"),
        ("grona artor", "Gröna ärtor"),  # å, ä, ö last
        ("körsbärstomater", "Körsbärstomater"),
        ("krossade tomater", "Krossade tomater"),
        ("tomater, krossade", None),  # the name is cut at the comma before it gets here
    ],
)
def test_matches_case_plurals_and_accents(name, expected):
    assert _match(name) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("hackad persilja", "Persilja"),
        ("Riven ost gratäng", "Ost"),
        ("hackad färsk körvel", None),
        ("gul lök finhackad", "Gul lök"),
    ],
)
def test_an_ingredient_inside_the_line_name_matches(name, expected):
    assert _match(name) == expected


def test_the_most_specific_ingredient_wins():
    assert _match("hackad gul lök") == "Gul lök"
    assert _match("röd lök") == "Röd lök"
    assert _match("lök") == "Lök"


def test_the_ingredient_that_ends_where_the_name_ends_wins_a_tie():
    household = ["Smör", "Smörgåsgurka"]
    assert _match("smör", household) == "Smör"
    assert IngredientMatcher([("a", "Ost"), ("b", "Mogen")]).match("mogen ost") == "a"


@pytest.mark.parametrize(
    "name",
    [
        "jordnötssmör",  # no match on part of a word
        "kokosmjölk",
        "vitlöksolja",
        "tomater",  # a longer ingredient name never matches a shorter line
        "",
        "   ",
        "®",
    ],
)
def test_no_match_is_none(name):
    assert _match(name) is None


def test_part_of_a_word_is_not_a_match_but_a_whole_word_is():
    household = ["Lök", "Smör", "Mjölk"]
    assert _match("vitlök", household) is None
    assert _match("jordnötssmör", household) is None
    assert _match("mjölkchoklad", household) is None
    assert _match("lök", household) == "Lök"


def test_an_empty_household_matches_nothing():
    assert IngredientMatcher([]).match("salt") is None


def test_an_exact_name_beats_a_name_that_contains_it():
    household = ["Ost", "Riven ost"]
    assert _match("riven ost", household) == "Riven ost"
    assert _match("ost", household) == "Ost"


def test_the_first_ingredient_wins_when_names_are_the_same():
    assert IngredientMatcher([("a", "Salt"), ("b", "salt")]).match("salt") == "a"


def test_a_different_adjective_is_a_different_ingredient():
    assert _match("grön lök", ["Gul lök", "Röd lök"]) is None
