"""The shopping lists' rules without a database (#76): which lists there are, where an ingredient goes, what a dinner
needs, and what a rebuild writes."""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID, uuid4

from app.repositories.protocols import RecipeSideFields, StoredShoppingItem, StoredShoppingList
from app.services.packs import Taken
from app.services.shopping import ShoppingService
from app.services.shopping_build import (
    BIG,
    PERISHABLES,
    Wanted,
    WantedLine,
    place,
    shopping_days,
    wanted_lines,
)

MONDAY, SATURDAY = 0, 5
FIRST = date(2026, 12, 14)  # a Monday
PLAN = uuid4()
ONION, FISH, PASTA = uuid4(), uuid4(), uuid4()


def _days(first: date, last: date, *, today: date = FIRST, earliest=None, latest=None, big=MONDAY, weekly=MONDAY):
    return shopping_days(
        first,
        last,
        earliest=earliest or first,
        latest=latest or last,
        today=today,
        big_weekday=big,
        weekly_weekday=weekly,
    )


def test_a_plan_has_a_big_list_and_a_list_for_each_weekly_shopping_day_up_to_its_last_dinner():
    specs = _days(FIRST, FIRST + timedelta(days=15))

    assert [(s.kind, s.shopping_day) for s in specs] == [
        (BIG, FIRST),
        (PERISHABLES, FIRST + timedelta(days=7)),
        (PERISHABLES, FIRST + timedelta(days=14)),
    ]
    assert [(s.first_day, s.last_day) for s in specs] == [
        (FIRST, FIRST + timedelta(days=15)),
        (FIRST + timedelta(days=7), FIRST + timedelta(days=13)),
        (FIRST + timedelta(days=14), FIRST + timedelta(days=15)),
    ]


def test_the_big_shop_is_the_last_big_weekday_on_or_before_the_first_day_but_not_before_today():
    # Plan starting on a Wednesday, big shop on Saturdays: the Saturday before it was before today, so it is today.
    wednesday = FIRST + timedelta(days=2)
    specs = _days(wednesday, wednesday + timedelta(days=3), today=wednesday, big=SATURDAY, weekly=SATURDAY)
    assert specs[0].shopping_day == wednesday
    # The weekly Saturday inside the plan starts a list of its own.
    assert [s.shopping_day for s in specs[1:]] == [wednesday + timedelta(days=3)]
    # A plan that started earlier keeps its big shop in the past.
    started = _days(wednesday, wednesday + timedelta(days=3), today=FIRST + timedelta(days=5), big=SATURDAY)
    assert started[0].shopping_day == FIRST - timedelta(days=2)


def test_a_hand_added_dinner_after_the_plan_adds_the_weeks_it_reaches_and_one_before_widens_the_big_list():
    specs = _days(
        FIRST + timedelta(days=1),
        FIRST + timedelta(days=3),
        earliest=FIRST,
        latest=FIRST + timedelta(days=16),
    )

    assert [s.shopping_day for s in specs] == [FIRST, FIRST + timedelta(days=7), FIRST + timedelta(days=14)]
    assert specs[0].first_day == FIRST and specs[0].last_day == FIRST + timedelta(days=3)
    assert specs[-1].last_day == FIRST + timedelta(days=16)


def test_a_dinner_goes_on_the_latest_shopping_day_on_or_before_it_and_dry_goods_of_the_plan_on_the_big_list():
    first, last = FIRST, FIRST + timedelta(days=15)
    specs = _days(first, last, latest=FIRST + timedelta(days=20))
    week_2 = FIRST + timedelta(days=9)

    def listed(day, fresh):
        return place(specs, day, fresh=fresh, first_day=first, last_day=last).shopping_day

    assert listed(week_2, fresh=True) == FIRST + timedelta(days=7)
    assert listed(week_2, fresh=False) == FIRST
    assert listed(FIRST + timedelta(days=6), fresh=True) == FIRST
    assert listed(FIRST + timedelta(days=7), fresh=True) == FIRST + timedelta(days=7)
    # Outside the plan (a hand-added day) dry goods go on the week's own list too.
    assert listed(FIRST + timedelta(days=20), fresh=False) == FIRST + timedelta(days=14)


def _recipe(*lines, servings=4):
    return SimpleNamespace(
        servings=servings, lines=[SimpleNamespace(ingredient_id=i, amount=Decimal(a)) for i, a in lines]
    )


def _dinner(day, recipe_id, servings=4, side=None):
    return SimpleNamespace(plan_id=PLAN, day=day, recipe_id=recipe_id, servings=servings, side=side)


def _ingredient(name, fresh=False):
    return SimpleNamespace(name=name, base_unit="g", fresh=fresh, store_category_id=uuid4())


def test_a_dinner_needs_its_lines_scaled_less_what_its_packs_cover_and_never_below_zero():
    recipe_id, side_id, plain = uuid4(), uuid4(), uuid4()
    recipes = {
        recipe_id: _recipe((ONION, 200), (FISH, 600)),
        side_id: _recipe((ONION, 50), servings=2),
    }
    ingredients = {ONION: _ingredient("Lök", fresh=True), FISH: _ingredient("Fisk"), PASTA: _ingredient("Pasta")}
    specs = _days(FIRST, FIRST + timedelta(days=2))
    packs = {(PLAN, FIRST): [Taken(uuid4(), FISH, 800, 800)]}
    dinners = [
        _dinner(FIRST, recipe_id, servings=6, side=RecipeSideFields(recipe_id=side_id)),
        _dinner(FIRST + timedelta(days=1), recipe_id, side=RecipeSideFields(recipe_id=side_id)),
        # A plain ingredient has no amount, so no line; a dinner before today counts for nothing.
        _dinner(FIRST + timedelta(days=2), recipe_id, side=SimpleNamespace(ingredient_id=plain)),
        _dinner(FIRST - timedelta(days=1), recipe_id),
    ]

    lines = wanted_lines(
        specs, dinners, packs, recipes, ingredients, first_day=FIRST, last_day=FIRST + timedelta(days=2), today=FIRST
    )

    amounts = {(key, ingredients[ingredient].name): line.amount for (key, ingredient), line in lines.items()}
    # Day 1 (6 servings): Lök 300 + side 150, and 100 g of its 900 g Fisk is left after the 800 g pack. Day 2: Lök
    # 200 + 100 (the side), Fisk 600. Day 3: Lök 200, Fisk 600.
    assert amounts == {
        (BIG, "Lök"): Decimal("950.0000"),
        (BIG, "Fisk"): Decimal("1300.0000"),
    }


def test_a_line_fully_covered_by_the_freezer_is_not_wanted_at_all():
    recipe_id = uuid4()
    ingredients = {FISH: _ingredient("Fisk")}
    packs = {(PLAN, FIRST): [Taken(uuid4(), FISH, 600, 600)]}

    lines = wanted_lines(
        _days(FIRST, FIRST),
        [_dinner(FIRST, recipe_id)],
        packs,
        {recipe_id: _recipe((FISH, 600))},
        ingredients,
        first_day=FIRST,
        last_day=FIRST,
        today=FIRST,
    )

    assert lines == {}


# ───────── A rebuild writes only what differs ─────────


class FakeRepo:
    """The lists and rows in memory, counting every write."""

    def __init__(self) -> None:
        self.lists: list[StoredShoppingList] = []
        self.rows: list[StoredShoppingItem] = []
        self.writes = 0

    async def lock_lists(self, household_id, list_ids=None):
        return list(self.lists)

    async def items(self, household_id, list_ids=None):
        return list(self.rows)

    async def create_lists(self, household_id, plan_id, lists):
        self.writes += 1
        self.lists += [StoredShoppingList(i, plan_id, k, d, f, last) for i, k, d, f, last in lists]

    async def update_list(self, household_id, list_id, shopping_day, first_day, last_day):
        self.writes += 1
        self.lists = [
            StoredShoppingList(s.id, s.plan_id, s.kind, shopping_day, first_day, last_day) if s.id == list_id else s
            for s in self.lists
        ]

    async def delete_lists(self, household_id, list_ids):
        self.writes += 1
        self.lists = [s for s in self.lists if s.id not in list_ids]
        self.rows = [r for r in self.rows if r.list_id not in list_ids]

    async def insert_items(self, household_id, items):
        self.writes += 1
        self.rows += list(items)

    async def update_item(self, household_id, item_id, **fields):
        self.writes += 1
        self.rows = [
            StoredShoppingItem(**{**row.__dict__, **fields}) if row.id == item_id else row for row in self.rows
        ]

    async def delete_items(self, household_id, item_ids):
        self.writes += 1
        self.rows = [r for r in self.rows if r.id not in item_ids]


class Listener:
    def __init__(self) -> None:
        self.heard = 0

    def changed(self, household_id: str) -> None:
        self.heard += 1


def _wanted(amount: str, specs=None) -> Wanted:
    specs = specs or _days(FIRST, FIRST + timedelta(days=2))
    return Wanted(
        plan_id=PLAN,
        lists=specs,
        lines={(BIG, ONION): WantedLine(Decimal(amount), "Lök", "g", UUID(int=7))},
    )


def _sync(service: ShoppingService, wanted: Wanted | None) -> bool:
    return asyncio.run(service.sync("org", wanted))


def test_a_rebuild_that_finds_nothing_to_change_writes_nothing_and_tells_nobody():
    repo, listener = FakeRepo(), Listener()
    service = ShoppingService(repo, listener)

    assert _sync(service, _wanted("200")) is True
    writes, heard = repo.writes, listener.heard
    assert writes > 0 and heard == 1

    assert _sync(service, _wanted("200")) is False
    assert (repo.writes, listener.heard) == (writes, heard)


def test_a_rebuild_rewrites_only_the_planned_amount_and_keeps_what_the_household_did():
    repo, listener = FakeRepo(), Listener()
    service = ShoppingService(repo, listener)
    _sync(service, _wanted("200"))
    row = repo.rows[0]
    # Bought 50 of it, and 30 of the rest found at home, and ticked.
    repo.rows[0] = StoredShoppingItem(
        **{**row.__dict__, "settled": Decimal(50), "status": "inBasket", "at_home_amount": Decimal(30)}
    )

    assert _sync(service, _wanted("300")) is True

    kept = repo.rows[0]
    assert (kept.id, kept.planned, kept.settled, kept.status, kept.at_home_amount) == (
        row.id,
        Decimal(300),
        Decimal(50),
        "inBasket",
        Decimal(30),
    )
    # The plan no longer needs it: the row stays, planned 0, because something was bought; its amount is gone.
    assert _sync(service, Wanted(PLAN, _wanted("1").lists, {})) is True
    assert len(repo.rows) == 1 and repo.rows[0].planned == 0 and repo.rows[0].amount <= 0
    assert repo.rows[0].at_home_amount is None
    # A row nothing refers to any more is deleted.
    repo.rows[0] = StoredShoppingItem(**{**repo.rows[0].__dict__, "settled": Decimal(0)})
    assert _sync(service, Wanted(PLAN, _wanted("1").lists, {})) is True
    assert repo.rows == []


def test_no_plan_or_another_plan_removes_the_lists():
    repo, listener = FakeRepo(), Listener()
    service = ShoppingService(repo, listener)
    _sync(service, _wanted("200"))
    first_ids = {s.id for s in repo.lists}

    other = Wanted(uuid4(), _wanted("1").lists, {})
    assert _sync(service, other) is True
    assert {s.id for s in repo.lists}.isdisjoint(first_ids) and repo.rows == []

    assert _sync(service, None) is True and repo.lists == []
    assert _sync(service, None) is False


def test_a_list_keeps_its_id_when_its_days_change_and_a_weekly_list_is_keyed_by_its_day():
    repo, listener = FakeRepo(), Listener()
    service = ShoppingService(repo, listener)
    _sync(service, _wanted("200", _days(FIRST, FIRST + timedelta(days=9))))
    before = {s.shopping_day: s.id for s in repo.lists}

    # The last dinner moves: the weekly list's last day changes, not its id. The big list's day moves, id stays.
    moved = _days(
        FIRST + timedelta(days=1), FIRST + timedelta(days=9), today=FIRST + timedelta(days=1), big=1, weekly=0
    )
    assert _sync(service, _wanted("200", moved)) is True

    after = {s.kind: s for s in repo.lists}
    assert after[BIG].id == before[FIRST] and after[PERISHABLES].id == before[FIRST + timedelta(days=7)]
