"""What is used up of what was bought or found at home (#395), without a database."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from uuid import UUID

import pytest

from app.repositories.protocols import StoredShoppingItem, StoredShoppingList
from app.services.shopping_leftovers import surplus
from app.services.shopping_used import dump_needs, eaten, load_needs, use_up

TODAY = date(2026, 12, 28)
BIG, WEEK_2, WEEK_3 = UUID(int=1), UUID(int=2), UUID(int=3)
FISH, ONION = UUID(int=11), UUID(int=12)


def day(offset: int) -> date:
    return TODAY + timedelta(days=offset)


def row(list_id=BIG, ingredient=FISH, *, number=100, **fields) -> StoredShoppingItem:
    values = {"planned": 0, "adjust": 0, "settled": 0, "bought": 0, "used": 0} | fields
    amounts = {k: Decimal(v) for k, v in values.items() if k in ("planned", "adjust", "settled", "bought", "used")}
    rest = {k: v for k, v in values.items() if k not in amounts}
    return StoredShoppingItem(
        **{
            "id": UUID(int=number),
            "list_id": list_id,
            "ingredient_id": ingredient,
            "name": "x",
            "unit": "g",
            "store_category_id": None,
            "status": "toBuy",
            "at_home_amount": None,
            "origin": "recipe",
        }
        | amounts
        | rest
    )


def shop(list_id=BIG, needs: dict | None = None, offset=-7) -> StoredShoppingList:
    """A list, with what its days need by (ingredient, plain) and offset from today. None: from before #395."""
    stored = (
        None
        if needs is None
        else dump_needs({line: {day(n): Fraction(a) for n, a in days.items()} for line, days in needs.items()})
    )
    return StoredShoppingList(list_id, None, "big", day(offset), day(offset), day(offset), stored)


def used(rows, lists, *, past=None, frozen=None, spare=None, planned=None) -> list[int]:
    result = use_up(
        rows,
        lists,
        past=past or {},
        frozen={key: Decimal(a) for key, a in (frozen or {}).items()},
        spare={key: Decimal(a) for key, a in (spare or {}).items()},
        planned={key: Decimal(a) for key, a in (planned or {}).items()},
        today=TODAY,
    )
    by_id = {entry.id: entry for entry in result}
    return [by_id[entry.id].used for entry in rows]


def test_needs_are_stored_exactly_and_read_back():
    needs = {(FISH, False): {day(0): Fraction(200, 3)}, (ONION, True): {day(1): Fraction(1)}}
    assert load_needs(dump_needs(needs)) == needs
    assert dump_needs({(FISH, False): {}}) == {}


@pytest.mark.parametrize("dinners", range(1, 8))
@pytest.mark.parametrize("each", [Fraction(200, 3), Fraction(1, 3), Fraction(2, 3), Fraction(1, 7)])
def test_thirds_add_up_so_a_bought_row_never_shows_a_rounding_crumb(dinners, each):
    """All of it is bought, and the days pass one at a time: what is left is always exactly what is still needed."""
    from app.services.sides import rounded

    settled = rounded(each * dinners)
    for passed in range(1, dinners + 1):
        left = dinners - passed
        needs = {(FISH, False): {day(n - 1): each for n in range(left + 1)}}
        settled -= eaten(needs, TODAY)[(FISH, False)]
        assert settled == rounded(each * left)


def test_a_passed_day_uses_what_it_needed_and_never_more_than_there_is():
    needs = {(FISH, False): {-1: 600, 1: 400}}
    assert used([row(settled=1000)], [shop(needs=needs)]) == [600]
    # The earliest dinner ate what there was.
    assert used([row(settled=500)], [shop(needs=needs)]) == [500]
    # Nothing was bought for it.
    assert used([row(planned=400)], [shop(needs=needs)]) == [0]
    # Today's dinner is not eaten until midnight.
    assert used([row(settled=600)], [shop(needs={(FISH, False): {0: 600}})]) == [0]


def test_several_days_passed_at_once_are_the_same_as_one_at_a_time():
    at_once = used([row(settled=1500)], [shop(needs={(FISH, False): {-6: 300, -3: 500, -1: 200, 2: 500}})])
    assert at_once == [1000]


def test_a_list_from_before_uses_the_days_worked_out_from_the_plan():
    past = {BIG: {(FISH, False): {day(-2): Fraction(600)}}}
    assert used([row(settled=800)], [shop()], past=past) == [600]
    # A list that has stored its needs doesn't look at them.
    assert used([row(settled=800)], [shop(needs={})], past=past) == [0]


def test_a_row_moved_to_another_list_is_used_where_the_dinner_is():
    """800 was moved from the big list and bought on week 2's: the dinner passes, and a later need isn't hidden."""
    moved, bought = row(planned=800, adjust=-800), row(WEEK_2, number=101, adjust=800, settled=800, bought=800)
    rows = [moved, bought]
    assert used(rows, [shop(needs={(FISH, False): {-1: 800}}), shop(WEEK_2, needs={}, offset=-1)]) == [800, 0]
    after = replace(moved, used=Decimal(800), planned=Decimal(600))
    assert after.amount == 600 and bought.amount == 0


def test_each_list_uses_its_own_and_never_both():
    rows = [row(settled=600), row(WEEK_2, number=101, settled=400)]
    lists = [
        shop(needs={(FISH, False): {-1: 600}}),
        shop(WEEK_2, needs={(FISH, False): {1: 400}}, offset=0),
    ]
    assert used(rows, lists, planned={(WEEK_2, FISH): 400}) == [600, 0]
    # A pack for week 2's dinner uses week 2's.
    fresh = [replace(lists[0], needs={}), lists[1]]
    assert used(rows, fresh, frozen={(WEEK_2, FISH): 400}, planned={(BIG, FISH): 600}) == [0, 400]


def test_a_carried_row_is_eaten_before_the_ordinary_one_and_its_source_with_it():
    source = row(ingredient=ONION, settled=300, bought=300)
    carried = row(WEEK_2, ONION, number=101, planned=300, previously_bought=True)
    ordinary = row(WEEK_2, ONION, number=102, planned=100, settled=100, bought=100)
    lists = [shop(needs={}), shop(WEEK_2, needs={(ONION, False): {-1: 200, 1: 200}}, offset=-2)]
    # The carried row was not ticked, so it has nothing to use, but 200 of what it stood for is eaten.
    assert used([source, carried, ordinary], lists) == [200, 0, 0]
    left = replace(source, used=Decimal(200))
    assert surplus([left]) == {(BIG, ONION): 100}
    # Found at home in the inventory: its row is used too.
    ticked = replace(carried, settled=Decimal(300))
    assert used([source, ticked, ordinary], lists) == [200, 200, 0]


def test_a_new_pack_uses_what_it_covers_and_what_is_free_in_it_uses_only_what_is_left_over():
    lists = [shop(needs={}), shop(WEEK_2, needs={}, offset=0)]
    # 1400 bought for two dinners, one of them now takes an 800 pack.
    assert used([row(settled=1400)], lists, frozen={(BIG, FISH): 800}, planned={(BIG, FISH): 600}) == [800]
    # Nothing takes the pack: it holds what was left over, and never what a coming dinner needs.
    assert used([row(settled=1400)], lists, spare={FISH: 1000}, planned={(BIG, FISH): 600}) == [800]
    # Left over on one list, frozen for a dinner on another: used once.
    rows = [row(settled=500), row(WEEK_2, number=101)]
    assert used(rows, lists, frozen={(WEEK_2, FISH): 500}) == [500, 0]
    # Never on a list, or another ingredient: nothing.
    assert used([row(settled=500)], lists, spare={ONION: 900}) == [0]


def test_a_plain_side_counts_one_for_each_dinner():
    side = row(ingredient=ONION, origin="side", settled=2)
    assert used([side], [shop(needs={(ONION, True): {-1: 1, 1: 1}})]) == [1]


def test_what_is_used_is_not_left_over():
    bought = row(settled=1000, bought=1000)
    assert surplus([bought]) == {(BIG, FISH): 1000}
    assert surplus([replace(bought, used=Decimal(1000))]) == {}
    assert surplus([replace(bought, used=Decimal(600), planned=Decimal(300))]) == {(BIG, FISH): 100}
