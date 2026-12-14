"""Freezer packs: which packs a dinner takes and how well the freezer covers a recipe, on their own."""

import uuid
from datetime import date
from decimal import Decimal

from app.generated.models import FreezerMode
from app.repositories.protocols import StoredFreezerPack
from app.services.packs import (
    Need,
    assign,
    claimed_totals,
    coverage_of,
    has_unclaimed,
    needs_of,
    stock_of,
    take,
)

PORK = uuid.UUID("00000000-0000-4000-8000-000000000001")
TORTILLA = uuid.UUID("00000000-0000-4000-8000-000000000002")
SALT = uuid.UUID("00000000-0000-4000-8000-000000000003")
WHOLE, LOOSE = FreezerMode.WHOLE_PACK, FreezerMode.LOOSE


def pack(ingredient: uuid.UUID, size: int, added: int = 1) -> StoredFreezerPack:
    return StoredFreezerPack(id=uuid.uuid4(), ingredient_id=ingredient, size=size, added_on=date(2026, 12, added))


def test_needs_scale_to_the_servings_round_up_and_add_the_main_and_its_side():
    modes = {PORK: WHOLE, TORTILLA: LOOSE}
    main = ([(PORK, Decimal("600")), (SALT, Decimal("5"))], 4, 5)
    side = ([(TORTILLA, Decimal("3")), (PORK, Decimal("10"))], 2, 5)

    assert needs_of([main, side], modes) == [
        Need(ingredient_id=PORK, amount=775, mode=WHOLE),
        Need(ingredient_id=TORTILLA, amount=8, mode=LOOSE),
    ]


def test_a_whole_pack_takes_the_closest_single_pack_and_the_oldest_on_a_tie():
    packs = [pack(PORK, 400, 1), pack(PORK, 600, 2), pack(PORK, 600, 3)]
    stock = stock_of(packs)

    taken = take(stock, Need(ingredient_id=PORK, amount=550, mode=WHOLE))

    assert [(t.pack_id, t.amount) for t in taken] == [(packs[1].id, 600)]
    assert [p.left for p in stock] == [400, 0, 600]


def test_a_whole_pack_takes_a_pair_when_it_is_closer_than_any_single_pack():
    packs = [pack(PORK, 300), pack(PORK, 300), pack(PORK, 900)]

    taken = take(stock_of(packs), Need(ingredient_id=PORK, amount=620, mode=WHOLE))

    assert [t.pack_id for t in taken] == [packs[0].id, packs[1].id]


def test_a_whole_pack_never_takes_from_a_pack_that_is_partly_used():
    packs = [pack(PORK, 500), pack(PORK, 500)]
    stock = stock_of(packs)
    stock[0].left = 200

    taken = take(stock, Need(ingredient_id=PORK, amount=200, mode=WHOLE))

    assert [t.pack_id for t in taken] == [packs[1].id]


def test_a_loose_need_takes_a_pack_it_empties_exactly_first():
    packs = [pack(TORTILLA, 8, 1), pack(TORTILLA, 5, 2), pack(TORTILLA, 8, 3)]

    taken = take(stock_of(packs), Need(ingredient_id=TORTILLA, amount=5, mode=LOOSE))

    assert [(t.pack_id, t.amount) for t in taken] == [(packs[1].id, 5)]


def test_a_loose_need_empties_the_smallest_first_and_tops_up_from_the_next():
    packs = [pack(TORTILLA, 8, 1), pack(TORTILLA, 3, 2), pack(TORTILLA, 8, 3)]
    stock = stock_of(packs)

    taken = take(stock, Need(ingredient_id=TORTILLA, amount=10, mode=LOOSE))

    assert [(t.pack_id, t.amount) for t in taken] == [(packs[1].id, 3), (packs[0].id, 7)]
    assert [p.left for p in stock] == [1, 0, 8]


def test_a_need_the_stock_cannot_cover_takes_what_there_is():
    packs = [pack(TORTILLA, 4)]

    taken = take(stock_of(packs), Need(ingredient_id=TORTILLA, amount=10, mode=LOOSE))

    assert [(t.pack_id, t.amount) for t in taken] == [(packs[0].id, 4)]


def test_the_largest_need_gets_the_large_pack_before_an_earlier_smaller_one():
    small, large = pack(PORK, 500, 1), pack(PORK, 1000, 2)
    stock = stock_of([small, large])
    monday = ("mon", [Need(ingredient_id=PORK, amount=450, mode=WHOLE)])
    saturday = ("sat", [Need(ingredient_id=PORK, amount=1000, mode=WHOLE)])

    assigned = assign([monday, saturday], stock)

    assert [t.pack_id for t in assigned["sat"]] == [large.id]
    assert [t.pack_id for t in assigned["mon"]] == [small.id]


def test_equal_needs_go_to_the_earlier_day_and_the_older_pack():
    old, new = pack(PORK, 500, 1), pack(PORK, 500, 2)
    stock = stock_of([old, new])
    need = Need(ingredient_id=PORK, amount=500, mode=WHOLE)

    assigned = assign([("mon", [need]), ("tue", [need])], stock)

    assert [t.pack_id for t in assigned["mon"]] == [old.id]
    assert [t.pack_id for t in assigned["tue"]] == [new.id]
    assert claimed_totals(assigned) == {PORK: 1000}


def test_a_pack_is_never_claimed_twice():
    only = pack(PORK, 500)
    need = Need(ingredient_id=PORK, amount=500, mode=WHOLE)

    assigned = assign([("mon", [need]), ("tue", [need])], stock_of([only]))

    assert list(assigned) == ["mon"]


def test_coverage_is_full_when_every_need_is_covered_and_a_whole_pack_counts_whatever_its_size():
    stock = stock_of([pack(PORK, 1200), pack(TORTILLA, 8)])
    needs = [Need(ingredient_id=PORK, amount=600, mode=WHOLE), Need(ingredient_id=TORTILLA, amount=8, mode=LOOSE)]

    coverage, taken = coverage_of(needs, stock)

    assert coverage == "full"
    assert sorted(t.amount for t in taken) == [8, 1200]
    assert [p.left for p in stock] == [1200, 8]  # reading the coverage uses nothing up


def test_coverage_is_partial_when_a_loose_need_is_only_covered_in_part_or_one_need_has_no_pack():
    assert coverage_of([Need(ingredient_id=TORTILLA, amount=8, mode=LOOSE)], stock_of([pack(TORTILLA, 5)]))[0] == (
        "partial"
    )
    both = [Need(ingredient_id=PORK, amount=600, mode=WHOLE), Need(ingredient_id=TORTILLA, amount=8, mode=LOOSE)]
    assert coverage_of(both, stock_of([pack(PORK, 600)]))[0] == "partial"


def test_coverage_is_none_without_packs_or_without_needs():
    assert coverage_of([Need(ingredient_id=PORK, amount=600, mode=WHOLE)], stock_of([]))[0] == "none"
    assert coverage_of([], stock_of([pack(PORK, 600)]))[0] == "none"


def test_an_ingredient_is_unclaimed_while_one_of_its_packs_has_something_left():
    packs = [pack(PORK, 500)]
    stock = stock_of(packs)
    assert has_unclaimed(stock, PORK)
    assert not has_unclaimed(stock, TORTILLA)
    assert not has_unclaimed(stock, None)

    take(stock, Need(ingredient_id=PORK, amount=500, mode=WHOLE))

    assert not has_unclaimed(stock, PORK)
