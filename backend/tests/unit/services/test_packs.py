"""Freezer packs: which packs a dinner takes and how well the freezer covers a recipe, on their own."""

import uuid
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from app.generated.models import FreezerMode
from app.repositories.protocols import StoredFreezerPack
from app.services.extras import DAY, NO_EXTRA, Extra, settle
from app.services.packs import (
    Need,
    assign,
    claimed_totals,
    coverage_of,
    has_unclaimed,
    needs_of,
    pack_offer,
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


def test_coverage_is_full_when_the_packs_give_all_of_every_need():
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


def dinner(grams: str, servings: int, tolerance: int = 20, ingredient: uuid.UUID = PORK) -> Need:
    """The need of a dinner cooked at `servings`, of a recipe that needs `grams` per serving, thawed whole."""
    lines = [(ingredient, Decimal(grams))]
    [need] = needs_of([(lines, 1, servings)], {ingredient: WHOLE}, servings, tolerance, main_protein=PORK)
    return need


def offered(needs: list[Need], *packs: StoredFreezerPack) -> int | None:
    offer = pack_offer(needs, stock_of(packs))
    return None if offer is None else offer.servings


def taken_sizes(need: Need, *sizes: int) -> list[int]:
    return [taken.amount for taken in take(stock_of([pack(need.ingredient_id, size) for size in sizes]), need)]


def test_a_pack_that_is_too_big_is_left_and_the_closest_that_is_not_is_taken():
    assert taken_sizes(dinner("250", 3), 1536) == []
    assert taken_sizes(dinner("250", 6), 1536) == [1536]
    # A smaller pack, a pair of them, and never a pair that is too big together.
    assert taken_sizes(dinner("250", 3), 1536, 200) == [200]
    assert taken_sizes(dinner("250", 3), 1536, 200, 300) == [200, 300]
    assert taken_sizes(dinner("250", 3), 700, 700) == [700]


def test_a_pack_is_too_big_only_beyond_the_tolerance_and_with_a_whole_serving_to_spare():
    need = dinner("250", 10)
    assert (need.too_big(3000), need.too_big(3001)) == (False, True)
    # 24% over, but less than half a serving more: there is nothing to save.
    assert not dinner("250", 2).too_big(620)
    assert dinner("250", 2, tolerance=0).too_big(625)
    assert not dinner("250", 2, tolerance=0).too_big(624)
    assert not dinner("250", 3).too_big(1)


@pytest.mark.parametrize("tolerance", [0, 1, 20])
@pytest.mark.parametrize("per_serving", ["250", "133.3333", "0.4", "0.75", "1.5", "7"])
def test_a_dinner_made_bigger_for_a_pack_always_keeps_it(per_serving, tolerance):
    """The pack never looks too big at the servings it gave, whatever rounding leaves, and it is still the one taken."""
    for own in range(1, 9):
        for size in range(1, 2000, 13):
            servings = offered([dinner(per_serving, own, tolerance)], pack(PORK, size))
            if servings is not None and servings > own:
                assert taken_sizes(dinner(per_serving, servings, tolerance), size) == [size]


@pytest.mark.parametrize("tolerance", [0, 1, 20])
@pytest.mark.parametrize("per_serving", ["250", "133.3333", "0.4", "0.75", "1.5", "7"])
def test_a_dinner_that_gets_a_leftovers_day_for_a_pack_keeps_the_pack(per_serving, tolerance):
    """The leftovers day has its own servings, not the pack's (#442), so the pack is judged at those: it is still the
    one taken when the plan is read exactly when `too_big_at` says that it isn't too big."""
    for own in range(1, 9):
        for size in range(1, 2000, 13):
            offer = pack_offer([dinner(per_serving, own, tolerance)], stock_of([pack(PORK, size)]))
            if offer is not None:
                for cooked in (own + 3, own + 4):
                    kept = taken_sizes(dinner(per_serving, cooked, tolerance), size) == [size]
                    assert kept is not offer.too_big_at(cooked)


@pytest.mark.parametrize("tolerance", [0, 1, 20])
@pytest.mark.parametrize("per_serving", ["250", "133.3333", "0.4", "0.75", "1.5", "7"])
@pytest.mark.parametrize("eater", [NO_EXTRA, Extra(DAY, 4, date(2026, 12, 14))], ids=["no extra", "leftovers day"])
def test_a_dinner_whose_pack_is_saved_keeps_it_when_the_plan_is_read(per_serving, tolerance, eater):
    """A pack that changed the extra is taken at the servings with the leftovers day and the box (#442), whatever
    rounding leaves."""
    both = 0
    for own in range(1, 9):
        for size in [*range(1, 40), *range(40, 4000, 13)]:
            stock = stock_of([pack(PORK, size)])
            settled = settle(
                leftover_friendly=True,
                freezable=True,
                own=own,
                fixed=0,
                day_servings=3,
                make_leftovers=False,
                free=[date(2026, 12, 15)],
                fit=lambda servings, stock=stock: pack_offer([dinner(per_serving, servings, tolerance)], stock),
                feeds=eater,
            )
            if settled.extra != eater:
                assert taken_sizes(dinner(per_serving, settled.total, tolerance), size) == [size]
                assert settled.extra.beside <= 3
                both += bool(settled.extra.beside)
    assert both


def test_the_offer_looks_at_the_closest_pack_whatever_its_size():
    assert offered([dinner("250", 3)], pack(PORK, 1536)) == 6
    assert offered([dinner("250", 3)], pack(PORK, 800)) is None
    assert offered([dinner("250", 3)], pack(PORK, 250)) == 1
    assert offered([dinner("250", 3)]) is None


def test_only_the_main_proteins_pack_is_offered():
    """Butter for 50 dinners, and 200 ml of something next to 3 pieces of the protein (#428)."""
    pork, butter = dinner("250", 3), dinner("3.3333", 3, ingredient=SALT)
    assert offered([pork, butter], pack(SALT, 500)) is None
    assert offered([butter], pack(SALT, 500)) is None
    pieces, cream = dinner("1", 3), dinner("66", 3, ingredient=SALT)
    assert offered([cream, pieces], pack(SALT, 5000)) is None
    assert offered([cream, pieces], pack(SALT, 5000), pack(PORK, 6)) == 6
    # A loose main protein changes nothing either.
    assert offered([replace(pork, mode=LOOSE)], pack(PORK, 1536)) is None


def test_a_pack_that_one_dinner_leaves_is_free_for_another():
    stock = stock_of([pack(PORK, 1536)])

    assigned = assign([("mon", [dinner("250", 3)]), ("tue", [dinner("250", 5)]), ("wed", [dinner("250", 6)])], stock)

    assert list(assigned) == ["wed"]


def test_coverage_counts_what_the_dinner_takes():
    def coverage(need: Need, *sizes: int) -> str:
        return coverage_of([need], stock_of([pack(PORK, size) for size in sizes]))[0]

    assert coverage(dinner("250", 3), 750) == "full"
    assert coverage(dinner("250", 3), 900) == "full"
    # Short, also within the tolerance: the rest is bought (#408).
    assert coverage(dinner("250", 3), 749) == "partial"
    assert coverage(dinner("250", 3), 450) == "partial"
    # Too big: left in the freezer (#411).
    assert coverage(dinner("250", 3), 1536) == "none"
    assert coverage(dinner("250", 3), 1536, 200) == "partial"
    assert coverage(dinner("250", 6), 1536) == "full"


def test_each_whole_pack_ingredient_is_judged_on_its_own():
    needs = [dinner("250", 6), dinner("50", 6, ingredient=SALT)]

    coverage, taken = coverage_of(needs, stock_of([pack(PORK, 1536), pack(SALT, 900)]))

    assert (coverage, [t.ingredient_id for t in taken]) == ("partial", [PORK])
