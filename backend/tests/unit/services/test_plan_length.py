"""The plan length suggestion's arithmetic, on its own."""

import uuid
from decimal import Decimal
from fractions import Fraction

from app.repositories.protocols import RecipeLineFields, StoredRecipe
from app.services.plan_length import amounts_per_serving, freezer_dinners, suggested_days

PORK = uuid.UUID("00000000-0000-4000-8000-000000000001")
BACON = uuid.UUID("00000000-0000-4000-8000-000000000002")
CREAM = uuid.UUID("00000000-0000-4000-8000-000000000003")


def recipe(
    lines: dict[uuid.UUID, str],
    *,
    servings: int = 4,
    proteins: tuple[uuid.UUID, ...] = (),
    main: uuid.UUID | None = None,
    is_side: bool = False,
) -> StoredRecipe:
    return StoredRecipe(
        id=uuid.uuid4(),
        name="Recept",
        servings=servings,
        cooking_minutes=30,
        lines=tuple(RecipeLineFields(ingredient_id=i, amount=Decimal(a)) for i, a in lines.items()),
        instructions=None,
        source_url=None,
        leftover_friendly=False,
        freezable=False,
        special_tags=(),
        main_protein_ingredient_id=main,
        emoji=None,
        favourite=False,
        is_side=is_side,
        sides=(),
        protein_ingredient_ids=proteins,
    )


def test_amounts_per_serving_use_only_the_main_protein_line():
    pork_with_bacon = recipe({PORK: "800", BACON: "100", CREAM: "200"}, proteins=(PORK, BACON), main=PORK)

    assert amounts_per_serving([pork_with_bacon]) == {PORK: [Fraction(200)]}


def test_amounts_per_serving_fall_back_to_the_first_protein_line_like_the_api():
    # The chosen main protein is no longer a protein, so the first protein line is the main one.
    stale_choice = recipe({BACON: "300", PORK: "800"}, proteins=(BACON,), main=PORK, servings=3)

    assert amounts_per_serving([stale_choice]) == {BACON: [Fraction(100)]}


def test_amounts_per_serving_skip_sides_and_recipes_without_a_protein():
    side = recipe({PORK: "400"}, proteins=(PORK,), is_side=True)
    vegetarian = recipe({CREAM: "200"})

    assert amounts_per_serving([side, vegetarian]) == {}


def test_amounts_per_serving_keep_fractions_exact():
    assert amounts_per_serving([recipe({PORK: "500"}, proteins=(PORK,), servings=3)]) == {PORK: [Fraction(500, 3)]}


def test_freezer_dinners_use_the_median_amount_per_serving():
    per_serving = {PORK: [Fraction(100), Fraction(150), Fraction(400)]}

    # Median 150 g a serving, 600 g a dinner at 4 servings: 2 400 g is exactly 4 dinners.
    assert freezer_dinners({PORK: 2400}, per_serving, servings=4) == 4
    assert freezer_dinners({PORK: 2399}, per_serving, servings=4) == 3


def test_freezer_dinners_skip_proteins_no_recipe_has_as_its_main_protein():
    assert freezer_dinners({PORK: 2400, BACON: 5000}, {PORK: [Fraction(150)]}, servings=4) == 4


def test_freezer_dinners_are_zero_when_a_pack_is_smaller_than_one_dinner():
    assert freezer_dinners({PORK: 500}, {PORK: [Fraction(150)]}, servings=4) == 0


def test_suggested_days_are_the_dinners_up_to_42():
    assert suggested_days(0) is None
    assert suggested_days(1) == 1
    assert suggested_days(42) == 42
    assert suggested_days(43) == 42
