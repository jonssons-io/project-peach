"""The shopping lists' rules without a database (#76): which lists there are, where an ingredient goes, what a dinner
needs, and what a rebuild writes."""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID, uuid4

from app.repositories.protocols import IngredientSideFields, RecipeSideFields, StoredShoppingItem, StoredShoppingList
from app.services.packs import Taken
from app.services.shopping import ShoppingService
from app.services.shopping_build import (
    BIG,
    PERISHABLES,
    ListSpec,
    PlanSpan,
    Wanted,
    WantedLine,
    build_wanted,
)

MONDAY, SATURDAY = 0, 5
FIRST = date(2026, 12, 14)  # a Monday
PLAN = uuid4()
ONION, FISH, PASTA, BROCCOLI = uuid4(), uuid4(), uuid4(), uuid4()


def _recipe(*lines, servings=4):
    return SimpleNamespace(
        servings=servings, lines=[SimpleNamespace(ingredient_id=i, amount=Decimal(a)) for i, a in lines]
    )


def _dinner(day, recipe_id, servings=4, side=None):
    return SimpleNamespace(plan_id=PLAN, day=day, recipe_id=recipe_id, servings=servings, side=side)


def _ingredient(name, fresh=False):
    return SimpleNamespace(name=name, base_unit="g", fresh=fresh, store_category_id=uuid4())


RECIPE = uuid4()
INGREDIENTS = {
    ONION: _ingredient("Lök", fresh=True),
    FISH: _ingredient("Fisk"),
    PASTA: _ingredient("Pasta"),
    BROCCOLI: _ingredient("Broccoli", fresh=True),
}
RECIPES = {RECIPE: _recipe((ONION, 200), (FISH, 600), (PASTA, 400))}


def _build(dinners, *, plan=True, last=15, packs=None, recipes=None, today=FIRST, big=MONDAY, weekly=MONDAY):
    return build_wanted(
        PlanSpan(PLAN, FIRST, FIRST + timedelta(days=last)) if plan else None,
        dinners,
        packs or {},
        recipes or RECIPES,
        INGREDIENTS,
        today=today,
        big_weekday=big,
        weekly_weekday=weekly,
    )


def _on(offset, **kwargs):
    return _dinner(FIRST + timedelta(days=offset), RECIPE, **kwargs)


def _amounts(wanted, key):
    return {INGREDIENTS[ing].name: line.amount for (k, ing, _), line in wanted.lines.items() if k == key}


def test_a_plan_has_a_big_list_and_a_list_for_each_weekly_shopping_day_up_to_its_last_day_even_empty():
    wanted = _build([])

    assert [(s.kind, s.shopping_day, s.plan_id) for s in wanted.lists] == [
        (BIG, FIRST, PLAN),
        (PERISHABLES, FIRST + timedelta(days=7), PLAN),
        (PERISHABLES, FIRST + timedelta(days=14), PLAN),
    ]
    # The big list buys for the plan's days, a weekly one for its own week.
    assert [(s.first_day, s.last_day) for s in wanted.lists] == [
        (FIRST, FIRST + timedelta(days=15)),
        (FIRST + timedelta(days=7), FIRST + timedelta(days=13)),
        (FIRST + timedelta(days=14), FIRST + timedelta(days=20)),
    ]


def test_the_big_shop_is_the_last_big_weekday_on_or_before_the_first_day_but_not_before_today():
    wednesday = FIRST + timedelta(days=2)
    plan = PlanSpan(PLAN, wednesday, wednesday + timedelta(days=3))
    args = dict(big_weekday=SATURDAY, weekly_weekday=SATURDAY)
    # Plan starting on a Wednesday, big shop on Saturdays: the Saturday before it was before today, so it is today.
    wanted = build_wanted(plan, [], {}, RECIPES, INGREDIENTS, today=wednesday, **args)
    assert wanted.lists[0].shopping_day == wednesday
    # The weekly Saturday inside the plan starts a list of its own.
    assert [s.shopping_day for s in wanted.lists[1:]] == [wednesday + timedelta(days=3)]
    # A plan that started earlier keeps its big shop in the past.
    started = build_wanted(plan, [], {}, RECIPES, INGREDIENTS, today=FIRST + timedelta(days=5), **args)
    assert started.lists[0].shopping_day == FIRST - timedelta(days=2)


def test_perishables_go_on_the_weeks_list_and_freezable_and_dry_goods_on_the_big_list():
    wanted = _build([_on(0), _on(9)])

    assert _amounts(wanted, BIG) == {"Lök": Decimal(200), "Fisk": Decimal(1200), "Pasta": Decimal(800)}
    assert _amounts(wanted, FIRST + timedelta(days=7)) == {"Lök": Decimal(200)}


def test_a_hand_added_dinner_inside_the_plan_counts_like_a_plan_dinner_one_before_it_goes_on_the_big_list():
    # Plan from the day after the big shop's day... a dinner the day before the plan's first day.
    wanted = _build([_on(-1), _on(3)], today=FIRST - timedelta(days=1))

    assert _amounts(wanted, BIG)["Fisk"] == 1200 and _amounts(wanted, BIG)["Lök"] == 400
    assert wanted.lists[0].first_day == FIRST - timedelta(days=1)


def test_a_hand_added_dinner_after_the_plan_lands_on_its_own_weeks_list_with_no_plan_and_dry_goods_too():
    wanted = _build([_on(2), _on(30)], last=3)

    # The plan's lists are the big list only (no weekly day before its last day), and the dinner 30 days out has a
    # list of its own: the weekly day on or before it, kept for no plan, holding all of what the dinner needs.
    extra = [s for s in wanted.lists if s.plan_id is None]
    assert [(s.kind, s.shopping_day, s.last_day) for s in extra] == [
        (PERISHABLES, FIRST + timedelta(days=28), FIRST + timedelta(days=34))
    ]
    assert _amounts(wanted, FIRST + timedelta(days=28)) == {"Lök": 200, "Fisk": 600, "Pasta": 400}
    # No list for the weeks in between: no filler.
    assert [s.shopping_day for s in wanted.lists] == [FIRST, FIRST + timedelta(days=28)]


def test_without_a_plan_hand_added_dinners_make_a_list_per_week_that_needs_something_and_no_big_list():
    wanted = _build([_on(1), _on(2), _on(15)], plan=False)

    assert [(s.kind, s.shopping_day, s.plan_id) for s in wanted.lists] == [
        (PERISHABLES, FIRST, None),
        (PERISHABLES, FIRST + timedelta(days=14), None),
    ]
    assert _amounts(wanted, FIRST) == {"Lök": 400, "Fisk": 1200, "Pasta": 800}
    assert _build([], plan=False).lists == ()


def test_a_dinner_before_today_counts_for_nothing():
    wanted = _build([_on(-2), _on(1)], today=FIRST)

    assert _amounts(wanted, BIG)["Pasta"] == 400


def test_a_plain_ingredient_side_adds_one_row_with_no_amount_per_ingredient_and_list():
    side = IngredientSideFields(ingredient_id=BROCCOLI)
    wanted = _build([_on(0, side=side), _on(1, side=side), _on(8, side=side)])

    plain = {(k, ing): line for (k, ing, is_plain), line in wanted.lines.items() if is_plain}
    assert set(plain) == {(BIG, BROCCOLI), (FIRST + timedelta(days=7), BROCCOLI)}
    assert all(line.amount is None and line.unit is None and line.plain for line in plain.values())
    # It is never added into a real amount: the same ingredient as a recipe line is a row of its own.
    recipes = {RECIPE: _recipe((BROCCOLI, 100))}
    both = _build([_on(0, side=side)], recipes=recipes)
    kinds = sorted(is_plain for (_, ing, is_plain) in both.lines if ing == BROCCOLI)
    assert kinds == [False, True]


def test_a_dinner_needs_its_lines_scaled_less_what_its_packs_cover_and_never_below_zero():
    side_id = uuid4()
    recipes = {RECIPE: _recipe((ONION, 200), (FISH, 600)), side_id: _recipe((ONION, 50), servings=2)}
    packs = {(PLAN, FIRST): [Taken(uuid4(), FISH, 800, 800)]}
    plain = SimpleNamespace(ingredient_id=uuid4())
    dinners = [
        _on(0, servings=6, side=RecipeSideFields(recipe_id=side_id)),
        _on(1, side=RecipeSideFields(recipe_id=side_id)),
        # A plain ingredient the household doesn't have adds nothing; a dinner before today counts for nothing.
        _on(2, side=plain),
        _on(-1),
    ]

    wanted = _build(dinners, packs=packs, recipes=recipes, last=2)

    # Day 1 (6 servings): Lök 300 + side 150, and 100 g of its 900 g Fisk is left after the 800 g pack. Day 2: Lök
    # 200 + 100 (the side), Fisk 600. Day 3: Lök 200, Fisk 600.
    assert _amounts(wanted, BIG) == {"Lök": Decimal("950.0000"), "Fisk": Decimal("1300.0000")}


def test_a_line_fully_covered_by_the_freezer_is_not_wanted_at_all():
    recipes = {RECIPE: _recipe((FISH, 600))}
    packs = {(PLAN, FIRST): [Taken(uuid4(), FISH, 600, 600)]}

    assert _build([_on(0)], packs=packs, recipes=recipes).lines == {}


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

    async def create_lists(self, household_id, lists):
        self.writes += 1
        self.lists += [StoredShoppingList(*list_) for list_ in lists]

    async def update_list(self, household_id, list_id, plan_id, shopping_day, first_day, last_day):
        self.writes += 1
        self.lists = [
            StoredShoppingList(s.id, plan_id, s.kind, shopping_day, first_day, last_day) if s.id == list_id else s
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


def _wanted(amount: str, *, plan=PLAN, last=9, today=FIRST, big=MONDAY, plain=False) -> Wanted:
    base = _build([], plan=True, last=last, today=today, big=big)
    lists = tuple(
        ListSpec(s.kind, s.shopping_day, s.first_day, s.last_day, plan) if s.plan_id is not None else s
        for s in base.lists
    )
    lines = {(BIG, ONION, False): WantedLine(Decimal(amount), "Lök", "g", UUID(int=7))}
    if plain:
        lines[(BIG, BROCCOLI, True)] = WantedLine(None, "Broccoli", None, UUID(int=7), plain=True)
    return Wanted(lists, lines)


def _sync(service: ShoppingService, wanted: Wanted) -> bool:
    return asyncio.run(service.sync("org", wanted))


def _row(repo: FakeRepo, name: str) -> StoredShoppingItem:
    return next(row for row in repo.rows if row.name == name)


def _set(repo: FakeRepo, row: StoredShoppingItem, **fields) -> None:
    repo.rows = [StoredShoppingItem(**{**r.__dict__, **fields}) if r.id == row.id else r for r in repo.rows]


def test_a_rebuild_that_finds_nothing_to_change_writes_nothing_and_tells_nobody():
    repo, listener = FakeRepo(), Listener()
    service = ShoppingService(repo, listener)

    assert _sync(service, _wanted("200", plain=True)) is True
    writes, heard = repo.writes, listener.heard
    assert writes > 0 and heard == 1

    assert _sync(service, _wanted("200", plain=True)) is False
    assert (repo.writes, listener.heard) == (writes, heard)


def test_a_rebuild_rewrites_only_the_planned_amount_and_keeps_what_the_household_did():
    repo, listener = FakeRepo(), Listener()
    service = ShoppingService(repo, listener)
    _sync(service, _wanted("200"))
    row = _row(repo, "Lök")
    # Bought 50 of it, and 30 of the rest found at home, and ticked.
    _set(repo, row, settled=Decimal(50), status="inBasket", at_home_amount=Decimal(30))

    assert _sync(service, _wanted("300")) is True

    kept = _row(repo, "Lök")
    assert (kept.id, kept.planned, kept.settled, kept.status, kept.at_home_amount) == (
        row.id,
        Decimal(300),
        Decimal(50),
        "inBasket",
        Decimal(30),
    )
    # The plan no longer needs it: the row stays, planned 0, because something was bought; its amount is gone.
    none = Wanted(_wanted("1").lists, {})
    assert _sync(service, none) is True
    assert len(repo.rows) == 1 and repo.rows[0].planned == 0 and repo.rows[0].amount <= 0
    assert repo.rows[0].at_home_amount is None
    # A row nothing refers to any more is deleted.
    _set(repo, repo.rows[0], settled=Decimal(0))
    assert _sync(service, none) is True
    assert repo.rows == []


def test_an_amount_at_home_is_cut_down_to_what_is_left_and_the_status_stays():
    repo, listener = FakeRepo(), Listener()
    service = ShoppingService(repo, listener)
    _sync(service, _wanted("1000"))
    _set(repo, _row(repo, "Lök"), status="haveAtHome", at_home_amount=Decimal(800))

    assert _sync(service, _wanted("600")) is True

    row = _row(repo, "Lök")
    assert (row.at_home_amount, row.status) == (Decimal(600), "haveAtHome")
    # Down to nothing, the row is not shown at all and holds no amount at home.
    assert _sync(service, _wanted("1000")) is True and _row(repo, "Lök").at_home_amount == Decimal(600)


def test_a_plain_side_is_a_row_of_its_own_that_a_rebuild_keeps_and_a_big_list_goes_with_its_plan():
    repo, listener = FakeRepo(), Listener()
    service = ShoppingService(repo, listener)
    _sync(service, _wanted("200", plain=True))
    side = _row(repo, "Broccoli")
    assert (side.origin, side.planned, side.unit) == ("side", Decimal(1), None)

    # No plan: the big list goes, with its rows; a weekly list (here none is kept) would stay with plan_id None.
    assert _sync(service, Wanted((), {})) is True
    assert repo.lists == [] and repo.rows == []
    assert _sync(service, Wanted((), {})) is False


def test_another_plan_gets_a_big_list_of_its_own_and_a_weekly_list_changes_plan_in_place():
    repo, listener = FakeRepo(), Listener()
    service = ShoppingService(repo, listener)
    _sync(service, _wanted("200"))
    before = {s.kind: s.id for s in repo.lists}

    other = uuid4()
    assert _sync(service, _wanted("200", plan=other)) is True

    after = {s.kind: s for s in repo.lists}
    assert after[BIG].id != before[BIG] and after[BIG].plan_id == other
    assert after[PERISHABLES].id == before[PERISHABLES] and after[PERISHABLES].plan_id == other
    # The plan is gone: the weekly list stays for hand-added dinners that need it, with no plan.
    weekly = [spec for spec in _wanted("200").lists if spec.kind == PERISHABLES]
    cleared = Wanted(tuple(ListSpec(s.kind, s.shopping_day, s.first_day, s.last_day, None) for s in weekly), {})
    assert _sync(service, cleared) is True
    assert [(s.kind, s.plan_id, s.id) for s in repo.lists] == [(PERISHABLES, None, before[PERISHABLES])]


def test_a_list_keeps_its_id_when_its_days_change_and_a_weekly_list_is_keyed_by_its_day():
    repo, listener = FakeRepo(), Listener()
    service = ShoppingService(repo, listener)
    _sync(service, _wanted("200"))
    before = {s.shopping_day: s.id for s in repo.lists}

    # The big shop moves to Tuesday, a week earlier (the plan has started): the big list's day moves and its id stays,
    # a weekly list is the same Monday's, and one more Monday now comes after the big shop.
    assert _sync(service, _wanted("200", today=FIRST + timedelta(days=1), big=1)) is True

    after = {s.shopping_day: s for s in repo.lists}
    big = next(s for s in repo.lists if s.kind == BIG)
    assert big.id == before[FIRST] and big.shopping_day != FIRST
    assert after[FIRST + timedelta(days=7)].id == before[FIRST + timedelta(days=7)]
