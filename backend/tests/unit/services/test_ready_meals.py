"""Which ready-made meals the planner gives a day (#239): one recipe, the fewest boxes, the oldest among those."""

import uuid
from datetime import date

import pytest

from app.repositories.protocols import ReadyMeal
from app.services.ready_meals import ReadyStock, cover

LASAGNE = uuid.UUID("00000000-0000-4000-8000-000000000001")
SOUP = uuid.UUID("00000000-0000-4000-8000-000000000002")


def _box(number: int, servings: int, added_on: date, recipe_id=LASAGNE) -> ReadyMeal:
    return ReadyMeal(
        id=uuid.UUID(f"00000000-0000-4000-8000-1{number:011d}"),
        recipe_id=recipe_id,
        recipe_name="Lasagne" if recipe_id == LASAGNE else "Soppa",
        servings=servings,
        added_on=added_on,
    )


def _ids(boxes) -> list[int]:
    return [int(str(box.id)[-11:]) for box in boxes]


D1, D2, D3, D4 = (date(2026, 11, day) for day in (1, 2, 3, 4))


def test_the_fewest_boxes_win_over_older_ones():
    boxes = [_box(1, 2, D1), _box(2, 2, D2), _box(3, 4, D3)]

    assert _ids(cover(boxes, 4)) == [3]


def test_among_the_fewest_boxes_the_oldest_are_taken():
    boxes = [_box(1, 2, D1), _box(2, 2, D2), _box(3, 2, D3)]

    assert _ids(cover(boxes, 4)) == [1, 2]


def test_a_newer_box_is_taken_when_the_older_ones_cannot_finish_the_job():
    # Two boxes are needed: 6 + 3 covers 8 only with the big one, which is the newest.
    boxes = [_box(1, 3, D1), _box(2, 2, D2), _box(3, 6, D3)]

    assert _ids(cover(boxes, 8)) == [1, 3]


def test_boxes_that_do_not_hold_enough_cover_nothing():
    assert cover([_box(1, 2, D1), _box(2, 1, D2)], 4) is None


def test_a_single_box_may_hold_more_than_the_day_needs():
    assert _ids(cover([_box(1, 6, D1)], 4)) == [1]


def test_the_recipe_that_needs_the_fewest_boxes_is_taken_then_the_one_with_the_oldest_box():
    stock = ReadyStock(
        [_box(1, 2, D1), _box(2, 2, D2), _box(3, 4, D3, SOUP), _box(4, 4, D4, LASAGNE)],
    )

    taken = stock.take(4, {LASAGNE, SOUP})

    # Both cover with one box; the lasagne's oldest box (D1... but its covering box is D4) loses to nothing: the
    # soup's covering box is older (D3).
    assert [meal.recipe_name for meal in taken] == ["Soppa"]


def test_equal_recipes_are_told_apart_by_the_oldest_box():
    stock = ReadyStock([_box(1, 4, D2, LASAGNE), _box(2, 4, D1, SOUP)])

    assert [meal.recipe_name for meal in stock.take(4, {LASAGNE, SOUP})] == ["Soppa"]


def test_only_the_wanted_recipes_are_considered_and_taken_boxes_are_gone():
    stock = ReadyStock([_box(1, 4, D1, SOUP), _box(2, 4, D2, LASAGNE)])

    assert [meal.id for meal in stock.take(4, {LASAGNE})] == [_box(2, 4, D2).id]
    assert stock.take(4, {LASAGNE}) is None
    assert [meal.recipe_name for meal in stock.take(4, {SOUP})] == ["Soppa"]
    assert stock.take(1, {SOUP, LASAGNE}) is None


def test_boxes_to_avoid_are_left_out():
    boxes = [_box(1, 4, D1), _box(2, 4, D2)]

    assert [meal.id for meal in ReadyStock(boxes, avoid={boxes[0].id}).take(4, {LASAGNE})] == [boxes[1].id]


@pytest.mark.parametrize("servings", [1, 4, 5, 9])
def test_what_is_taken_always_covers_the_servings(servings):
    boxes = [_box(1, 2, D1), _box(2, 3, D2), _box(3, 4, D3)]

    taken = cover(boxes, servings)

    assert sum(box.servings for box in taken) >= servings
