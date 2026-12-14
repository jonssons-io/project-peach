"""What a day that holds packs keeps, and what is back in the stock (`_Freezer.resolve`, #20). Pure code."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from uuid import UUID, uuid4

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

    def needs(self, recipe_id, servings, side=None):
        return [Need(ingredient_id=ING, amount=servings * 100, mode=self.mode)]


def _pack(size: int, taken: int = 0) -> StoredFreezerPack:
    return StoredFreezerPack(id=uuid4(), ingredient_id=ING, size=size, added_on=D1, taken=taken)


def _claim(day: date, servings: int = 4) -> _Claim:
    return _Claim(plan_id=PLAN, day=day, recipe_id=RECIPE, servings=servings, side=None)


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
