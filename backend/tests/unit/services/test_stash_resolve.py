"""What a day that holds packs keeps, and what is back in the stock (`_Freezer.resolve`, #20). Pure code."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

import pytest

from app.generated.models import FreezerMode
from app.repositories.protocols import StoredFreezerPack
from app.services.packs import Need, stock_of
from app.services.plans import _Claim, _Freezer, _signature

PLAN = uuid4()
RECIPE = uuid4()
ING = uuid4()
D1, D2, D3 = date(2026, 12, 15), date(2026, 12, 16), date(2026, 12, 17)


@dataclass(frozen=True)
class _Fixed(_Freezer):
    """A freezer whose recipe needs 600 of the ingredient, loose or whole."""

    mode: FreezerMode = FreezerMode.LOOSE

    def needs(self, recipe_id, servings, sides=()):
        return [Need(ingredient_id=ING, amount=servings * 100, mode=self.mode)]


def _pack(size: int, taken: int = 0) -> StoredFreezerPack:
    return StoredFreezerPack(id=uuid4(), ingredient_id=ING, size=size, added_on=D1, taken=taken)


def _claim(day: date, servings: int = 4) -> _Claim:
    return _Claim(plan_id=PLAN, day=day, recipe_id=RECIPE, servings=servings, sides=())


def _freezer(packs, held, mode=FreezerMode.LOOSE) -> _Fixed:
    return _Fixed(modes={ING: mode}, stock=stock_of(packs), recipes={}, held=held, mode=mode)


def _amounts(assigned, day: date) -> list[tuple[UUID, int, bool]]:
    return [(pack.pack_id, pack.amount, pack.deducted) for pack in assigned.get((PLAN, day), [])]


def test_a_day_keeps_the_packs_it_holds_and_the_others_take_what_is_left():
    pack = _pack(1000)
    claim = _claim(D1)
    held = {(PLAN, D1): (_signature(claim), [(pack.id, 400)])}

    assigned, left, kept = _freezer([pack], held).resolve([claim, _claim(D2)])

    assert kept == {(PLAN, D1)}
    assert _amounts(assigned, D1) == [(pack.id, 400, True)]
    # The second day needs 400 and the pack has 600 left after the first day's 400.
    assert _amounts(assigned, D2) == [(pack.id, 400, False)]
    assert left[0].left == 200


def test_a_dinner_that_changed_puts_its_packs_back():
    pack = _pack(1000)
    held = {(PLAN, D1): (_signature(_claim(D1, servings=4)), [(pack.id, 400)])}

    assigned, left, kept = _freezer([pack], held).resolve([_claim(D1, servings=6)])

    assert kept == set()
    assert _amounts(assigned, D1) == [(pack.id, 600, False)]
    assert left[0].left == 400


def test_a_day_that_is_not_among_the_claims_gives_its_packs_back():
    pack = _pack(600)
    held = {(PLAN, D1): (_signature(_claim(D1)), [(pack.id, 600)])}

    # A draft that replaces the day, or a day that went: the pack is free for the others.
    assigned, left, kept = _freezer([pack], held, FreezerMode.WHOLE_PACK).resolve([_claim(D2, servings=6)])

    assert kept == set()
    assert _amounts(assigned, D2) == [(pack.id, 600, False)]
    assert left[0].left == 0


def test_a_whole_pack_held_by_a_day_is_not_taken_by_another():
    pack = _pack(600)
    claim = _claim(D3)
    held = {(PLAN, D3): (_signature(claim), [(pack.id, 600)])}

    assigned, _, kept = _freezer([pack], held, FreezerMode.WHOLE_PACK).resolve([_claim(D1, servings=6), claim])

    assert kept == {(PLAN, D3)}
    assert _amounts(assigned, D3) == [(pack.id, 600, True)]
    # The earlier day finds the pack held: it is not touched, so it can't be taken as a whole pack.
    assert _amounts(assigned, D1) == []


OTHER = uuid4()


@dataclass(frozen=True)
class _TwoWhole(_Freezer):
    """A freezer whose recipe needs 100 of each of two ingredients per serving, both thawed whole, at 20% tolerance."""

    def needs(self, recipe_id, servings, sides=()):
        return [
            Need(ingredient, servings * 100, FreezerMode.WHOLE_PACK, servings=servings, tolerance=20)
            for ingredient in (ING, OTHER)
        ]


def _two(packs, held, now: datetime, thaw_days: int | None = 1) -> _TwoWhole:
    modes = {ING: FreezerMode.WHOLE_PACK, OTHER: FreezerMode.WHOLE_PACK}
    return _TwoWhole(
        modes=modes, stock=stock_of(packs), recipes={}, held=held, tolerance=20, thaw_days={ING: thaw_days}, now=now
    )


# D2 is 16 December: with one day to thaw, its moment is 18:00 in Sweden, 17:00 UTC, on the 15th.
@pytest.mark.parametrize(
    ("thaw_days", "now", "keeps"),
    [
        (1, datetime(2026, 12, 15, 16, 59, tzinfo=UTC), False),
        (1, datetime(2026, 12, 15, 17, 0, tzinfo=UTC), True),
        (0, datetime(2026, 12, 16, 7, 59, tzinfo=UTC), False),
        (0, datetime(2026, 12, 16, 8, 0, tzinfo=UTC), True),
        (None, datetime(2026, 12, 15, 22, 59, tzinfo=UTC), False),
        (None, datetime(2026, 12, 15, 23, 0, tzinfo=UTC), True),
    ],
)
def test_a_held_pack_that_is_too_big_goes_back_until_its_time_to_thaw(thaw_days, now, keeps):
    big = _pack(900)
    other = StoredFreezerPack(id=uuid4(), ingredient_id=OTHER, size=300, added_on=D1)
    claim = _claim(D2, servings=3)
    held = {(PLAN, D2): (_signature(claim), [(big.id, 900), (other.id, 300)])}

    assigned, left, kept = _two([big, other], held, now, thaw_days).resolve([claim])

    # What it holds of the other ingredient stays, and is still deducted.
    assert _amounts(assigned, D2) == ([(big.id, 900, True)] if keeps else []) + [(other.id, 300, True)]
    assert left[0].left == (0 if keeps else 900)
    assert kept == ({(PLAN, D2)} if keeps else set())


def test_a_pack_that_goes_back_can_be_taken_by_another_day_and_a_smaller_one_takes_its_place():
    big, small = _pack(900), _pack(200)
    claim, larger = _claim(D2, servings=3), _claim(D3, servings=9)
    held = {(PLAN, D2): (_signature(claim), [(big.id, 900)])}

    assigned, _, kept = _two([big, small], held, datetime(2026, 12, 14, tzinfo=UTC)).resolve([claim, larger])

    assert kept == set()
    assert _amounts(assigned, D2) == [(small.id, 200, False)]
    assert _amounts(assigned, D3) == [(big.id, 900, False)]


def test_a_held_pack_that_fits_or_is_too_small_stays():
    now = datetime(2026, 12, 14, tzinfo=UTC)
    for size in (100, 300, 360):
        held_pack = _pack(size)
        claim = _claim(D2, servings=3)
        held = {(PLAN, D2): (_signature(claim), [(held_pack.id, size)])}
        assigned, _, kept = _two([held_pack], held, now).resolve([claim])
        assert (_amounts(assigned, D2), kept) == ([(held_pack.id, size, True)], {(PLAN, D2)})
