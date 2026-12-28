"""Freezer packs: which packs a dinner takes, and how well the freezer covers a recipe. Plain code with no I/O.

Nothing here is stored. The service works the assignment out from the packs, the plans and the recipes every time a
plan is read (see `PlanService`), so a changed pack, recipe or day shows at once and no pack is ever claimed twice.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from fractions import Fraction
from itertools import combinations
from math import ceil, floor
from typing import Hashable
from uuid import UUID

from app.generated.models import FreezerMode
from app.repositories.protocols import StoredFreezerPack

FULL = "full"
PARTIAL = "partial"
NONE = "none"

# Sorting: full coverage first.
COVERAGE_RANK = {FULL: 0, PARTIAL: 1, NONE: 2}


@dataclass
class StockPack:
    """A pack and how much of it is still unclaimed."""

    id: UUID
    ingredient_id: UUID
    size: int
    left: int


# The freezer as the planner sees it, in the order the packs are listed: by ingredient A–Ö, oldest first.
Stock = list[StockPack]


def stock_of(packs: Iterable[StoredFreezerPack]) -> Stock:
    """A fresh stock from the packs, which are listed by ingredient A–Ö and oldest first (`list_for_household`)."""
    return [StockPack(id=pack.id, ingredient_id=pack.ingredient_id, size=pack.size, left=pack.size) for pack in packs]


def copy_of(stock: Stock) -> Stock:
    return [StockPack(id=pack.id, ingredient_id=pack.ingredient_id, size=pack.size, left=pack.left) for pack in stock]


@dataclass(frozen=True)
class Need:
    """How much of one freezable ingredient a dinner needs, in the ingredient's base unit.

    `exact` is the amount before it was rounded up, `servings` what the dinner is cooked at and `tolerance` the
    household's pack tolerance in percent: together they say which packs are too big for the dinner (`too_big`).
    Without a tolerance no pack is. `main_protein` marks the recipe's main protein, the only ingredient whose pack can
    change a dinner's extra (`pack_offer`, #428).
    """

    ingredient_id: UUID
    amount: int
    mode: FreezerMode
    exact: Fraction | None = field(default=None, compare=False)
    servings: int = field(default=1, compare=False)
    tolerance: int | None = field(default=None, compare=False)
    main_protein: bool = field(default=False, compare=False)

    def at(self, servings: int) -> Need:
        """The need of the same dinner cooked at `servings`."""
        exact = (self.exact or Fraction(self.amount)) * servings / self.servings
        return replace(self, amount=max(1, ceil(exact)), exact=exact, servings=servings)

    def gives(self, total: int) -> int:
        """The servings that `total` of the ingredient gives, rounded half up. It depends on what one serving needs, not
        on the servings the dinner has, so a dinner made bigger for a pack always finds that the pack fits it."""
        return floor(total * self.servings / (self.exact or Fraction(self.amount)) + Fraction(1, 2))

    def within_tolerance(self, total: int) -> bool:
        return abs(total - self.amount) * 100 <= (self.tolerance or 0) * self.amount

    def too_big(self, total: int) -> bool:
        """Whether whole packs of this total stay in the freezer rather than go to the dinner (#411): they are bigger
        than the need beyond the tolerance, and give at least one serving more than the dinner is cooked at."""
        if self.tolerance is None or total <= self.amount or self.within_tolerance(total):
            return False
        return self.gives(total) > self.servings


@dataclass(frozen=True)
class Taken:
    """What a dinner takes of one pack: all of it for a whole-pack ingredient, a part for a loose one."""

    pack_id: UUID
    ingredient_id: UUID
    size: int
    amount: int
    # The active plan has taken it out of the freezer already (stored, 031-stash-deduction), not just claimed it.
    deducted: bool = False


# One recipe's part of a dinner: its lines (ingredient, amount for its own servings), those servings, and the servings
# the dinner is cooked at.
Part = tuple[Iterable[tuple[UUID, Decimal]], int, int]


def needs_of(
    parts: Iterable[Part],
    modes: Mapping[UUID, FreezerMode],
    servings: int = 1,
    tolerance: int | None = None,
    main_protein: UUID | None = None,
) -> list[Need]:
    """The freezable ingredients a dinner needs. `modes` holds the freezer mode of each ingredient that can be frozen;
    any other ingredient needs nothing from the freezer. The amounts of an ingredient that several lines or recipes
    (the main and its side) have are added, then rounded up to a whole base unit. In the order of first appearance.
    `servings` is what the dinner is cooked at, `tolerance` the pack tolerance and `main_protein` the recipe's main
    protein (see `Need`)."""
    totals: dict[UUID, Fraction] = {}
    # A part's factor is its own: a side recipe's isn't the servings the dinner is cooked at.
    for lines, base, made in parts:
        for ingredient_id, amount in lines:
            if ingredient_id in modes:
                scaled = Fraction(amount) * made / base
                totals[ingredient_id] = totals.get(ingredient_id, Fraction(0)) + scaled
    return [
        Need(
            ingredient_id,
            max(1, ceil(total)),
            modes[ingredient_id],
            total,
            servings,
            tolerance,
            ingredient_id == main_protein,
        )
        for ingredient_id, total in totals.items()
    ]


def take(stock: Stock, need: Need) -> list[Taken]:
    """Take the packs for one need from the stock, which it uses up, and return what it took.

    A whole-pack ingredient takes the closest total to the need of one untouched pack or of two, among those that
    aren't too big for the dinner (`Need.too_big`); on a tie a single pack beats a pair, and then the older packs win.
    A loose one takes a pack whose remainder is exactly the need, otherwise empties the smallest remainders first (the
    older on a tie), the last of them only in part. A need the stock can't cover takes what there is.
    """
    packs = [pack for pack in stock if pack.ingredient_id == need.ingredient_id and pack.left > 0]
    if need.mode == FreezerMode.WHOLE_PACK:
        whole = [pack for pack in packs if pack.left == pack.size]
        pairs = [*combinations(whole, 1), *combinations(whole, 2)]
        choices = [choice for choice in pairs if not need.too_big(sum(pack.size for pack in choice))]
        if not choices:
            return []
        # `combinations` keeps the listed order, so the first of the closest is the oldest, and singles come first.
        best = min(choices, key=lambda choice: abs(sum(pack.size for pack in choice) - need.amount))
        return [_claim(pack, pack.size) for pack in best]
    exact = next((pack for pack in packs if pack.left == need.amount), None)
    if exact is not None:
        return [_claim(exact, need.amount)]
    taken: list[Taken] = []
    rest = need.amount
    for pack in sorted(packs, key=lambda pack: pack.left):
        if rest <= 0:
            break
        amount = min(pack.left, rest)
        taken.append(_claim(pack, amount))
        rest -= amount
    return taken


def _claim(pack: StockPack, amount: int) -> Taken:
    pack.left -= amount
    return Taken(pack_id=pack.id, ingredient_id=pack.ingredient_id, size=pack.size, amount=amount)


def assign(dinners: Sequence[tuple[Hashable, Sequence[Need]]], stock: Stock) -> dict[Hashable, list[Taken]]:
    """Assign packs to every dinner at once, from the stock, which it uses up.

    `dinners` are keyed by whatever identifies a dinner (its plan and day) and given in date order. The largest need
    goes first, then the earlier dinner, so a day with more servings gets its pick of the packs before an ordinary
    day does. Each dinner's packs come in the order the stock lists them. A dinner that takes nothing is left out.
    """
    needs = [(need, order) for order, (_, wanted) in enumerate(dinners) for need in wanted]
    needs.sort(key=lambda pair: (-pair[0].amount, pair[1]))
    taken: dict[Hashable, list[Taken]] = {}
    for need, order in needs:
        key = dinners[order][0]
        taken.setdefault(key, []).extend(take(stock, need))
    position = {pack.id: index for index, pack in enumerate(stock)}
    return {key: sorted(packs, key=lambda pack: position[pack.pack_id]) for key, packs in taken.items() if packs}


def coverage_of(needs: Sequence[Need], stock: Stock) -> tuple[str, list[Taken]]:
    """How well the stock covers a dinner, and the packs it would take, without using the stock up.

    Full: the packs give all of every need, so nothing of it has to be bought (#408). Partial: some packs, but not all.
    None: no pack, or nothing is needed. A pack that is too big for the dinner isn't taken, so it doesn't count.
    """
    left = copy_of(stock)
    taken: list[Taken] = []
    covered = 0
    for need in sorted(needs, key=lambda need: -need.amount):
        packs = take(left, need)
        taken.extend(packs)
        if sum(pack.amount for pack in packs) >= need.amount:
            covered += 1
    position = {pack.id: index for index, pack in enumerate(stock)}
    taken.sort(key=lambda pack: position[pack.pack_id])
    if needs and covered == len(needs):
        return FULL, taken
    return (PARTIAL, taken) if taken else (NONE, taken)


@dataclass(frozen=True)
class PackOffer:
    """The main protein's closest pack or pair for a dinner, when it differs from the need beyond the tolerance."""

    need: Need
    total: int

    @property
    def servings(self) -> int:
        """The servings of the dinner that the pack gives, at least 1."""
        return max(1, self.need.gives(self.total))

    def too_big_at(self, servings: int) -> bool:
        """Whether the pack would stay in the freezer if the dinner were cooked at `servings`."""
        return self.need.at(servings).too_big(self.total)


def pack_offer(needs: Sequence[Need], stock: Stock) -> PackOffer | None:
    """The pack that can change the extra of a dinner with these needs, or None when no pack does. `settle` decides
    what the extra becomes.

    Only the recipe's main protein counts, when it is thawed as whole packs (#428): an ingredient the recipe uses a
    little of never says how much is cooked, and amounts in different units are never compared. It gets its closest pack
    or pair from the stock, which isn't used up, whatever its size, since the extra can grow for one that is too big for
    the dinner as it is. None when it has no pack, and when the pack differs from the need by at most the tolerance.
    """
    need = next((need for need in needs if need.main_protein and need.mode == FreezerMode.WHOLE_PACK), None)
    if need is None:
        return None
    total = sum(pack.size for pack in take(copy_of(stock), replace(need, tolerance=None)))
    return None if total == 0 or need.within_tolerance(total) else PackOffer(need, total)


def claimed_totals(assigned: Mapping[Hashable, Sequence[Taken]]) -> dict[UUID, int]:
    """How much of each ingredient the assigned dinners claim. What a day has deducted is out of the freezer already,
    so it isn't counted."""
    totals: dict[UUID, int] = {}
    for packs in assigned.values():
        for pack in packs:
            if not pack.deducted:
                totals[pack.ingredient_id] = totals.get(pack.ingredient_id, 0) + pack.amount
    return totals


def has_unclaimed(stock: Stock, ingredient_id: UUID | None) -> bool:
    """Whether the ingredient still has a pack with something left."""
    return ingredient_id is not None and any(pack.ingredient_id == ingredient_id and pack.left > 0 for pack in stock)


class RunningStock:
    """The stock while the planner proposes days one after the other: it asks how well a recipe is covered, and claims
    the packs of the one it picked, so the days after it see what is left."""

    def __init__(self, stock: Stock, needs: Callable[[UUID, int], list[Need]]) -> None:
        self._stock = copy_of(stock)
        self._needs = needs

    def coverage(self, recipe_id: UUID, servings: int) -> str:
        return coverage_of(self._needs(recipe_id, servings), self._stock)[0]

    def fit(self, recipe_id: UUID, servings: int) -> PackOffer | None:
        """The main protein's pack for the recipe cooked at `servings`, or None when no pack changes anything (see
        `pack_offer`). It doesn't claim."""
        return pack_offer(self._needs(recipe_id, servings), self._stock)

    def claim(self, recipe_id: UUID, servings: int) -> None:
        for need in sorted(self._needs(recipe_id, servings), key=lambda need: -need.amount):
            take(self._stock, need)
