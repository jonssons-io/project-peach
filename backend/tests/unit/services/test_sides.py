"""How a dinner's sides are scaled, and the text a day's deducted packs are kept by."""

import uuid
from datetime import date
from decimal import Decimal
from fractions import Fraction
from types import SimpleNamespace

import pytest

from app.generated.models import FreezerMode
from app.repositories.protocols import IngredientSideFields, MainSide, RecipeSideFields
from app.services.packs import Need
from app.services.plans import CookingDinner, _signature, dinner_needs
from app.services.shopping_build import dinner_lines
from app.services.sides import side_amount, side_servings, unmeasured

MAIN, SLAW, CABBAGE, BROCCOLI, SALT = (uuid.UUID(int=n) for n in range(1, 6))
SLAW_SIDE, BROCCOLI_SIDE = RecipeSideFields(recipe_id=SLAW), IngredientSideFields(ingredient_id=BROCCOLI)


def _recipe(servings, lines, sides=()):
    return SimpleNamespace(
        servings=servings,
        lines=[SimpleNamespace(ingredient_id=i, amount=Decimal(a)) for i, a in lines],
        sides=sides,
    )


def test_a_side_recipe_with_its_own_servings_follows_the_dinner():
    """Jerk Pork for 3 with 5 servings of coleslaw, cooked for 6: 10 servings of coleslaw."""
    side = MainSide(SLAW_SIDE, always=True, servings=5)
    recipes = {MAIN: _recipe(3, [(SALT, 3)], (side,)), SLAW: _recipe(4, [(CABBAGE, 400)])}

    assert side_servings(recipes[MAIN], side, 6) == 10
    assert dinner_lines(recipes, MAIN, 6, [SLAW_SIDE]) == {SALT: 6, CABBAGE: 1000}


def test_a_side_recipe_without_servings_is_made_for_as_many_as_the_dinner():
    side = MainSide(SLAW_SIDE)
    recipes = {MAIN: _recipe(3, [(SALT, 3)], (side,)), SLAW: _recipe(4, [(CABBAGE, 400)])}

    assert side_servings(recipes[MAIN], side, 5) == 5
    assert dinner_lines(recipes, MAIN, 5, [SLAW_SIDE])[CABBAGE] == 500


def test_a_plain_side_scales_with_the_main():
    """400 g broccoli for 4, planned for 2: 200 g."""
    side = MainSide(BROCCOLI_SIDE, amount=Decimal(400))
    recipes = {MAIN: _recipe(4, [(SALT, 4)], (side,))}

    assert side_amount(recipes[MAIN], side, 2) == 200
    assert dinner_lines(recipes, MAIN, 2, [BROCCOLI_SIDE]) == {SALT: 2, BROCCOLI: 200}
    assert unmeasured(recipes, MAIN, [BROCCOLI_SIDE]) == []


def test_a_plain_side_without_an_amount_needs_nothing_that_can_be_added():
    recipes = {MAIN: _recipe(4, [(SALT, 4)], (MainSide(BROCCOLI_SIDE),))}

    assert dinner_lines(recipes, MAIN, 2, [BROCCOLI_SIDE]) == {SALT: 2}
    assert unmeasured(recipes, MAIN, [BROCCOLI_SIDE]) == [BROCCOLI]


def test_an_ingredient_in_the_main_and_two_sides_is_added_before_it_is_rounded():
    """A third of 100 g three times is 100 g, not 3 × 34."""
    cabbage = IngredientSideFields(ingredient_id=CABBAGE)
    sides = (MainSide(cabbage, always=True, amount=Decimal(100)), MainSide(SLAW_SIDE, always=True))
    recipes = {MAIN: _recipe(3, [(CABBAGE, 100)], sides), SLAW: _recipe(3, [(CABBAGE, 100)])}

    assert dinner_lines(recipes, MAIN, 1, [cabbage, SLAW_SIDE]) == {CABBAGE: Fraction(100)}
    assert dinner_needs(recipes, {CABBAGE: FreezerMode.LOOSE}, MAIN, 1, [cabbage, SLAW_SIDE]) == [
        Need(ingredient_id=CABBAGE, amount=100, mode=FreezerMode.LOOSE)
    ]


def test_a_side_the_recipe_no_longer_has_needs_nothing():
    recipes = {MAIN: _recipe(4, [(SALT, 4)]), SLAW: _recipe(4, [(CABBAGE, 400)])}

    assert dinner_lines(recipes, MAIN, 4, [SLAW_SIDE, BROCCOLI_SIDE]) == {SALT: 4}


RECIPE = "5d8a1f3e-2c4b-4e6a-9f7d-1b3c5e7a9d2f"
SIDE = "3a5c7e9b-1d3f-4a6c-8e0b-2d4f6a8c0e1b"


@pytest.mark.parametrize(
    ("sides", "text"),
    [
        # Written out, not built: production has these stored for the days that hold packs, and a day whose text
        # changed would give its packs back and take others.
        ((), f"{RECIPE}|6|"),
        ((IngredientSideFields(ingredient_id=uuid.UUID(SIDE)),), f"{RECIPE}|6|i{SIDE}"),
        ((RecipeSideFields(recipe_id=uuid.UUID(SIDE)),), f"{RECIPE}|6|r{SIDE}"),
        (
            (RecipeSideFields(recipe_id=uuid.UUID(SIDE)), IngredientSideFields(ingredient_id=uuid.UUID(SIDE))),
            f"{RECIPE}|6|i{SIDE},r{SIDE}",
        ),
        (
            (IngredientSideFields(ingredient_id=uuid.UUID(SIDE)), RecipeSideFields(recipe_id=uuid.UUID(SIDE))),
            f"{RECIPE}|6|i{SIDE},r{SIDE}",
        ),
    ],
)
def test_the_text_a_days_deducted_packs_are_kept_by(sides, text):
    dinner = CookingDinner(
        plan_id=uuid.uuid4(), day=date(2026, 12, 25), recipe_id=uuid.UUID(RECIPE), servings=6, sides=sides
    )

    assert _signature(dinner) == text
