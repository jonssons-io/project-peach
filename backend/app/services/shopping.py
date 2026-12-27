"""Shopping lists — the lists of the active plan and what the household does to them (#76).

What the lists hold comes from the plan: `PlanService.shopping_wanted` works out the lists and lines (app/services/
shopping_build.py), and `sync` reconciles the stored lists with it. A rebuild must never undo what the household did, so
a row keeps four numbers (032-shopping-lists): `planned`, what the plan needs now; `adjust`, what moves and extra items
add or take away; `settled`, what was bought or found at home for good; and `used`, what is gone of that since: eaten,
or in the freezer as a pack (#395, shopping_used.py). A rebuild writes `planned` and `used`. A row shows `planned +
adjust + used - settled` when that is above 0 and is kept when it is not, so what was bought doesn't come back.

Locks: `sync` runs under the plans lock and then locks every list of the household; an item write locks only the list
or lists it touches, in id order (a move locks two), so the two never wait for each other in a circle. Rows are read
after the locks are taken.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import Protocol
from uuid import UUID, uuid4

from app.generated.models import (
    ExtraItemInput,
    ProblemCode,
    Shopper,
    ShoppingFinishInput,
    ShoppingItem,
    ShoppingItemStatus,
    ShoppingList,
)
from app.repositories.protocols import (
    ShoppingRepositoryProtocol,
    StoredShopper,
    StoredShoppingItem,
    StoredShoppingList,
)
from app.services.errors import conflict, not_found, unprocessable
from app.services.household import Household
from app.services.member_names import MemberNames
from app.services.shopping_build import BIG, PLAIN_AMOUNT, LineKey, Wanted, WantedLine
from app.services.shopping_leftovers import plan_carry
from app.services.shopping_used import Line, dump_needs, use_up
from app.services.sides import QUANTUM

NOT_FOUND = "Shopping list or item not found."
TO_BUY = ShoppingItemStatus.TO_BUY.value
IN_BASKET = ShoppingItemStatus.IN_BASKET.value
HAVE_AT_HOME = ShoppingItemStatus.HAVE_AT_HOME.value
NEXT_TIME = ShoppingItemStatus.NEXT_TIME.value
SHOPPING_STATUSES = frozenset({IN_BASKET, NEXT_TIME})
ZERO = Decimal(0)
SIDE = "side"
EXTRA = "extra"
# NUMERIC(14, 4) holds amounts below this.
MAX_AMOUNT = Decimal(10) ** 10


class ShoppingChangesProtocol(Protocol):
    """Told when a household's shopping lists changed, for a push to the phones (#237). Nothing listens yet."""

    def changed(self, household_id: str) -> None: ...


class NoShoppingChanges:
    def changed(self, household_id: str) -> None:
        pass


def _shown(item: StoredShoppingItem) -> bool:
    return item.amount > 0


def _plain(item: StoredShoppingItem) -> bool:
    """An item with no amount: a plain ingredient side, or an extra item added without one (stored as 1, no unit)."""
    return item.origin == SIDE or (item.origin == EXTRA and item.unit is None)


def _item_model(item: StoredShoppingItem) -> ShoppingItem:
    # An item with no amount has no unit and nothing at home. A row that is no longer listed (bought) shows 0.
    plain = _plain(item)
    amount = max(item.amount, ZERO)
    at_home = None if plain or item.at_home_amount is None or amount == 0 else min(item.at_home_amount, amount)
    return ShoppingItem.model_validate(
        {
            "id": item.id,
            "ingredientId": item.ingredient_id,
            "name": item.name,
            "amount": None if plain else float(amount),
            "unit": None if plain else item.unit,
            "storeCategoryId": item.store_category_id,
            "status": item.status,
            "atHomeAmount": None if at_home is None else float(at_home),
            "previouslyBought": item.previously_bought,
        }
    )


def _list_model(
    stored: StoredShoppingList, items: Sequence[StoredShoppingItem], shoppers: Sequence[StoredShopper] = ()
) -> ShoppingList:
    shown = [item for item in items if _shown(item)]
    return ShoppingList.model_validate(
        {
            "id": stored.id,
            "planId": stored.plan_id,
            "kind": stored.kind,
            "shoppingDay": stored.shopping_day,
            "firstDay": stored.first_day,
            "lastDay": stored.last_day,
            "items": [_item_model(item) for item in shown],
            # Nothing left, and something on the list was bought or found at home for good.
            "finished": not shown and any(item.settled > 0 for item in items),
            "stillShopping": [
                Shopper.model_validate({"memberId": s.member_id, "name": s.name}) for s in shoppers if not s.done
            ],
        }
    )


def _clamped(item: StoredShoppingItem, planned: Decimal) -> Decimal | None:
    """The row's at-home amount once its planned amount is `planned`: never more than what is left."""
    if item.at_home_amount is None:
        return None
    left = planned + item.adjust + item.used - item.settled
    if left <= 0:
        return None
    return min(item.at_home_amount, left)


def _by_list(
    needs: Mapping[LineKey, Mapping[date, Fraction]], ids: Mapping[object, UUID]
) -> dict[UUID, dict[Line, Mapping[date, Fraction]]]:
    """What each day needs, per stored list."""
    lists: dict[UUID, dict[Line, Mapping[date, Fraction]]] = {}
    for (list_key, ingredient_id, plain), days in needs.items():
        if list_key in ids:
            lists.setdefault(ids[list_key], {})[(ingredient_id, plain)] = days
    return lists


class ShoppingService:
    def __init__(
        self,
        repo: ShoppingRepositoryProtocol,
        changes: ShoppingChangesProtocol | None = None,
        names: MemberNames | None = None,
    ) -> None:
        self._names = names
        self._repo = repo
        self._changes = changes or NoShoppingChanges()

    # ───────── Rebuild ─────────

    async def sync(self, household_id: str, wanted: Wanted) -> bool:
        """Make the stored lists match `wanted`, writing only what differs. True when something changed. The caller
        holds the household's plans lock."""
        lists = await self._repo.lock_lists(household_id)
        by_key = {(BIG if stored.kind == BIG else stored.shopping_day): stored for stored in lists}
        ids: dict[object, UUID] = {}
        create: list[tuple[UUID, UUID | None, str, object, object, object]] = []
        changed = False
        for spec in wanted.lists:
            existing = by_key.get(spec.key)
            # A big list belongs to one plan: another plan gets a list of its own.
            if existing is not None and existing.kind == BIG and existing.plan_id != spec.plan_id:
                existing = None
            if existing is None:
                ids[spec.key] = uuid4()
                create.append(
                    (ids[spec.key], spec.plan_id, spec.kind, spec.shopping_day, spec.first_day, spec.last_day)
                )
                continue
            ids[spec.key] = existing.id
            if (existing.plan_id, existing.shopping_day, existing.first_day, existing.last_day) != (
                spec.plan_id,
                spec.shopping_day,
                spec.first_day,
                spec.last_day,
            ):
                await self._repo.update_list(
                    household_id, existing.id, spec.plan_id, spec.shopping_day, spec.first_day, spec.last_day
                )
                changed = True
        kept = set(ids.values())
        stale = [stored for stored in lists if stored.id not in kept]
        rehome: list[StoredShoppingItem] = []
        if stale:
            drop, keep_plan_less, rehome, purge = await self._stale(
                household_id, stale, new_big=ids.get(BIG) is not None
            )
            if purge:
                await self._repo.delete_items(household_id, purge)
                changed = True
            if drop:
                await self._repo.delete_lists(household_id, drop)
                changed = True
            for stored in keep_plan_less:
                await self._repo.update_list(
                    household_id, stored.id, None, stored.shopping_day, stored.first_day, stored.last_day
                )
                changed = True
        if create:
            await self._repo.create_lists(household_id, create)  # type: ignore[arg-type]
            changed = True
        if rehome:
            await self._repo.insert_items(household_id, [replace(row, list_id=ids[BIG]) for row in rehome])
            changed = True
        list_days = {ids[spec.key]: spec.shopping_day for spec in wanted.lists}
        kept_lists = [stored for stored in lists if stored.id in kept]
        changed = await self._sync_items(household_id, wanted, ids, list_days, kept_lists) or changed
        await self._sync_needs(household_id, wanted, ids, lists)
        if changed:
            self._changes.changed(household_id)
        return changed

    async def _stale(
        self, household_id: str, stale: Sequence[StoredShoppingList], *, new_big: bool
    ) -> tuple[list[UUID], list[StoredShoppingList], list[StoredShoppingItem], list[UUID]]:
        """What to do with the lists the plan no longer wants (#78): one that holds a listed extra item is kept, with
        no plan, and goes when it holds none. A big list is the exception: the household has one, so when a new big
        list is made (`new_big`) the old one's extra items go into it, with their ids, and the old one is dropped.
        A kept list loses its other rows: what the plan needed there goes with the plan."""
        rows = await self._repo.items(household_id, [stored.id for stored in stale])
        extras: dict[UUID, list[StoredShoppingItem]] = {}
        for row in rows:
            if row.origin == EXTRA and _shown(row):
                extras.setdefault(row.list_id, []).append(row)
        drop: list[UUID] = []
        keep: list[StoredShoppingList] = []
        rehome: list[StoredShoppingItem] = []
        purge: list[UUID] = []
        for stored in stale:
            held = extras.get(stored.id)
            if not held:
                drop.append(stored.id)
            elif stored.kind == BIG and new_big:
                rehome.extend(held)
                drop.append(stored.id)
            else:
                purge.extend(row.id for row in rows if row.list_id == stored.id and row.origin != EXTRA)
                if stored.plan_id is not None:
                    keep.append(stored)
        return drop, keep, rehome, purge

    async def _sync_needs(
        self, household_id: str, wanted: Wanted, ids: dict[object, UUID], lists: Sequence[StoredShoppingList]
    ) -> None:
        """Store what each day needs of each list now, in the transaction that used the passed days up (#395). A list
        the plan no longer wants needs nothing. It is nothing a client sees, so it is no change to tell about."""
        needs = {list_id: dump_needs(lines) for list_id, lines in _by_list(wanted.needs, ids).items()}
        stored = {entry.id: entry.needs for entry in lists}
        for list_id in {*ids.values(), *stored}:
            if stored.get(list_id) != needs.get(list_id, {}):
                await self._repo.set_needs(household_id, list_id, needs.get(list_id, {}))

    async def _use_up(
        self,
        household_id: str,
        rows: Sequence[StoredShoppingItem],
        wanted: Wanted,
        ids: dict[object, UUID],
        lists: Sequence[StoredShoppingList],
    ) -> tuple[list[StoredShoppingItem], bool]:
        """Write what is eaten or in the freezer by now (shopping_used.py). The rows as they are then, and whether any
        changed."""
        here = {stored.id for stored in lists}
        now = use_up(
            [row for row in rows if row.list_id in here],
            lists,
            past=_by_list(wanted.past, ids),
            frozen={(ids[key], ing): amount for (key, ing, plain), amount in wanted.frozen.items() if key in ids},
            spare=wanted.spare,
            planned={(ids[key], ing): line.planned for (key, ing, plain), line in wanted.lines.items() if not plain},
            today=wanted.today or date.min,
        )
        used = {row.id: row for row in now}
        changed = False
        for row in rows:
            if row.id in used and used[row.id].used != row.used:
                await self._repo.update_item(household_id, row.id, used=used[row.id].used)
                changed = True
        return [used.get(row.id, row) for row in rows], changed

    async def _sync_items(
        self,
        household_id: str,
        wanted: Wanted,
        ids: dict[object, UUID],
        list_days: dict[UUID, date],
        lists: Sequence[StoredShoppingList],
    ) -> bool:
        listed = set(ids.values())
        rows = [row for row in await self._repo.items(household_id) if row.list_id in listed] if listed else []
        rows, used = await self._use_up(household_id, rows, wanted, ids, lists)
        existing = {
            (row.list_id, row.ingredient_id, row.origin == SIDE): row
            for row in rows
            if row.ingredient_id is not None and not row.previously_bought
        }
        wanted_keys = {
            (ids[list_key], ingredient_id, plain): line
            for (list_key, ingredient_id, plain), line in wanted.lines.items()
        }
        # Fresh goods bought for a dinner that went elsewhere are carried onto a later list that needs them (#80): they
        # are that list's `previouslyBought` row, and its ordinary row asks for that much less.
        carried = plan_carry(
            rows,
            list_days,
            {(key[0], key[1]): line.amount for key, line in wanted_keys.items() if not line.plain and line.amount},
            wanted.fresh,
            wanted.today or date.min,
        )
        changed = await self._sync_carried(household_id, rows, carried, wanted_keys) or used
        for key, amount in carried.items():
            line_key = (key[0], key[1], False)
            line = wanted_keys[line_key]
            if line.amount is not None and line.amount - amount <= 0:
                del wanted_keys[line_key]
            else:
                wanted_keys[line_key] = replace(line, amount=line.amount - amount)
        for key, line in wanted_keys.items():
            planned = line.planned
            row = existing.get(key)
            if row is None:
                await self._repo.insert_items(
                    household_id,
                    [
                        StoredShoppingItem(
                            id=uuid4(),
                            list_id=key[0],
                            ingredient_id=key[1],
                            name=line.name,
                            unit=line.unit,
                            store_category_id=line.store_category_id,
                            planned=planned,
                            adjust=ZERO,
                            settled=ZERO,
                            status=TO_BUY,
                            at_home_amount=None,
                            origin=SIDE if line.plain else "recipe",
                        )
                    ],
                )
                changed = True
                continue
            fields: dict[str, object] = {}
            if row.planned != planned:
                fields["planned"] = planned
            if row.name != line.name:
                fields["name"] = line.name
            if row.unit != line.unit:
                fields["unit"] = line.unit
            if row.store_category_id != line.store_category_id:
                fields["store_category_id"] = line.store_category_id
            # What is at home is never more than what is left; the status stays as it is.
            at_home = _clamped(row, planned)
            if at_home != row.at_home_amount:
                fields["at_home_amount"] = at_home
            if fields:
                await self._repo.update_item(household_id, row.id, **fields)
                changed = True
        for key, row in existing.items():
            if key in wanted_keys:
                continue
            if row.adjust == 0 and row.settled == 0:
                # Nothing is left of it: neither the plan nor a move nor a purchase refers to it, so it goes now and a
                # late change for it is 404 (a second rebuild finds nothing more to do).
                await self._repo.delete_items(household_id, [row.id])
                changed = True
                continue
            fields = {}
            if row.planned != 0:
                fields["planned"] = ZERO
            at_home = _clamped(row, ZERO)
            if at_home != row.at_home_amount:
                fields["at_home_amount"] = at_home
            if fields:
                await self._repo.update_item(household_id, row.id, **fields)
                changed = True
        return changed

    async def _sync_carried(
        self,
        household_id: str,
        rows: Sequence[StoredShoppingItem],
        carried: dict[tuple[UUID, UUID], Decimal],
        wanted_keys: dict[tuple[UUID, UUID, bool], WantedLine],
    ) -> bool:
        """Write the `previouslyBought` rows: one per list and ingredient holds the carried amount (the first by id when
        a move left more), and one that carries nothing any more is zeroed, or deleted when nothing is left of it."""
        held: dict[tuple[UUID, UUID], StoredShoppingItem] = {}
        for row in sorted(rows, key=lambda row: row.id):
            if row.previously_bought and row.ingredient_id is not None:
                held.setdefault((row.list_id, row.ingredient_id), row)
        changed = False
        for key, amount in carried.items():
            row = held.get(key)
            if row is None:
                line = wanted_keys[(key[0], key[1], False)]
                await self._repo.insert_items(
                    household_id,
                    [
                        StoredShoppingItem(
                            id=uuid4(),
                            list_id=key[0],
                            ingredient_id=key[1],
                            name=line.name,
                            unit=line.unit,
                            store_category_id=line.store_category_id,
                            planned=amount,
                            adjust=ZERO,
                            settled=ZERO,
                            status=TO_BUY,
                            at_home_amount=None,
                            origin="recipe",
                            previously_bought=True,
                        )
                    ],
                )
                changed = True
            elif row.planned != amount:
                fields: dict[str, object] = {"planned": amount}
                at_home = _clamped(row, amount)
                if at_home != row.at_home_amount:
                    fields["at_home_amount"] = at_home
                await self._repo.update_item(household_id, row.id, **fields)
                changed = True
        for key, row in held.items():
            if key in carried:
                continue
            if row.adjust == 0 and row.settled == 0:
                await self._repo.delete_items(household_id, [row.id])
                changed = True
            elif row.planned != 0:
                fields = {"planned": ZERO}
                at_home = _clamped(row, ZERO)
                if at_home != row.at_home_amount:
                    fields["at_home_amount"] = at_home
                await self._repo.update_item(household_id, row.id, **fields)
                changed = True
        return changed

    async def standing(
        self, household_id: str, *, lock: bool = True
    ) -> tuple[dict[UUID, date], tuple[StoredShoppingItem, ...]]:
        """The lists (id to shopping day) and all their rows, for what a plan change leaves over (#80). With `lock` the
        lists are locked FOR UPDATE first, so a finish that runs at the same time is wholly before or after."""
        lists = await (self._repo.lock_lists(household_id) if lock else self._repo.lists(household_id))
        items = await self._repo.items(household_id)
        return {stored.id: stored.shopping_day for stored in lists}, tuple(items)

    # ───────── Reading ─────────

    async def list(self, household: Household) -> list[ShoppingList]:
        return await self._models(household.id)

    async def _models(self, household_id: str, list_ids: Sequence[UUID] | None = None) -> list[ShoppingList]:
        lists = await self._repo.lists(household_id, list_ids)
        items: dict[UUID, list[StoredShoppingItem]] = {stored.id: [] for stored in lists}
        for item in await self._repo.items(household_id, list(items)):
            items[item.list_id].append(item)
        shoppers: dict[UUID, list[StoredShopper]] = {stored.id: [] for stored in lists}
        for shopper in await self._repo.shoppers(household_id, list(shoppers)):
            shoppers[shopper.list_id].append(shopper)
        return [_list_model(stored, items[stored.id], shoppers[stored.id]) for stored in lists]

    # ───────── Changes ─────────

    async def _locked(
        self, household_id: str, list_id: UUID, item_id: UUID | None = None, *, also: UUID | None = None
    ) -> tuple[list[StoredShoppingList], list[StoredShoppingItem], StoredShoppingItem | None]:
        """Lock the list (and `also`), and read its rows and the row `item_id`, which must be shown: 404 if the list or
        the row isn't there."""
        wanted = {list_id} if also is None else {list_id, also}
        lists = await self._repo.lock_lists(household_id, wanted)
        if not any(stored.id == list_id for stored in lists):
            raise not_found(NOT_FOUND)
        items = await self._repo.items(household_id, [stored.id for stored in lists])
        item = None
        if item_id is not None:
            item = next((row for row in items if row.id == item_id and row.list_id == list_id and _shown(row)), None)
            if item is None:
                raise not_found(NOT_FOUND)
        return lists, items, item

    async def _item(self, household_id: str, item_id: UUID) -> ShoppingItem:
        row = next(row for row in await self._repo.items(household_id) if row.id == item_id)
        return _item_model(row)

    async def set_status(
        self, household: Household, list_id: UUID, item_id: UUID, status: ShoppingItemStatus
    ) -> ShoppingItem:
        # Only the two things done while shopping make a shopper; `haveAtHome` and `toBuy` are inventory work (#167).
        shopping = status.value in SHOPPING_STATUSES
        # Clerk is asked before the list is locked, and only for a member who is not a shopper of the list yet.
        name = await self._name_to_store(household, list_id) if shopping else ""
        _, _, item = await self._locked(household.id, list_id, item_id)
        changed = False
        if item.status != status.value:
            await self._repo.update_item(household.id, item_id, status=status.value)
            changed = True
        # Putting something in the basket makes the caller a shopper again; this is what "still shopping" means (#167).
        if shopping and await self._start_shopping(household, list_id, name):
            changed = True
        if changed:
            self._changes.changed(household.id)
        return await self._item(household.id, item_id)

    async def _name_to_store(self, household: Household, list_id: UUID) -> str:
        """The caller's first name, when they are no shopper of the list yet (so nothing is stored for them)."""
        if self._names is None:
            return ""
        mine = [s for s in await self._repo.shoppers(household.id, [list_id]) if s.member_id == household.user_id]
        if mine:
            return ""
        return await self._names.first_name(household.id, household.user_id)

    async def _start_shopping(self, household: Household, list_id: UUID, name: str) -> bool:
        """The caller is a shopper still shopping (the list is locked). Whether the list's `stillShopping` grew."""
        mine = next(
            (s for s in await self._repo.shoppers(household.id, [list_id]) if s.member_id == household.user_id), None
        )
        if mine is None:
            await self._repo.add_shopper(household.id, list_id, household.user_id, name)
            return True
        if mine.done:
            await self._repo.set_shopper_done(household.id, list_id, household.user_id, False)
            return True
        return False

    async def set_at_home(
        self, household: Household, list_id: UUID, item_id: UUID, amount: float | None
    ) -> ShoppingItem:
        _, _, item = await self._locked(household.id, list_id, item_id)
        value = None if amount is None else Decimal(str(amount)).quantize(QUANTUM)
        if value is not None and value < 0:
            raise unprocessable(f"amount can't be below 0: {amount}.")
        value = value or None
        if value is not None and _plain(item):
            raise unprocessable(
                "An item with no amount (a plain side or an extra item without one) can't have an amount at home.",
                code=ProblemCode.AT_HOME_NOT_APPLICABLE,
            )
        if value is not None and value > item.amount:
            raise unprocessable(
                f"amount is more than the item's amount ({float(item.amount)}): {amount}.",
                code=ProblemCode.AT_HOME_TOO_LARGE,
            )
        if value != item.at_home_amount:
            await self._repo.update_item(household.id, item_id, at_home_amount=value)
            self._changes.changed(household.id)
        return await self._item(household.id, item_id)

    async def finish(
        self, household: Household, list_id: UUID, body: ShoppingFinishInput | None = None
    ) -> ShoppingList:
        """The caller is done (#167). What they put in `inBasket` goes in the shared basket; when nobody is still
        shopping, or `forEveryone`, the basket is settled; otherwise nothing else changes. No body at all settles, as
        finish did before there were shoppers."""
        in_basket = [] if body is None else list(dict.fromkeys(body.in_basket or []))
        everyone = True if body is None else bool(body.for_everyone)
        _, items, _ = await self._locked(household.id, list_id)
        changed = False
        # The body only adds to the basket: an id that isn't a shown row of this list is ignored, and a row that is in
        # it already is left as it is, so a replay does nothing.
        shown = {item.id: item for item in items if _shown(item)}
        for item_id in in_basket:
            item = shown.get(item_id)
            if item is not None and item.status != IN_BASKET:
                await self._repo.update_item(household.id, item.id, status=IN_BASKET)
                shown[item_id] = replace(item, status=IN_BASKET)
                changed = True
        shoppers = await self._repo.shoppers(household.id, [list_id])
        pending = [s for s in shoppers if not s.done and s.member_id != household.user_id]
        if everyone or not pending:
            if await self._settle(household, items, shown):
                changed = True
            if shoppers:
                await self._repo.delete_shoppers(household.id, list_id)
                changed = changed or any(not s.done for s in shoppers)
        else:
            mine = next((s for s in shoppers if s.member_id == household.user_id), None)
            if mine is not None and not mine.done:
                await self._repo.set_shopper_done(household.id, list_id, household.user_id, True)
                changed = True
        if changed:
            self._changes.changed(household.id)
        return (await self._models(household.id, [list_id]))[0]

    async def _settle(
        self, household: Household, items: Sequence[StoredShoppingItem], shown: dict[UUID, StoredShoppingItem]
    ) -> bool:
        """What is in the basket is bought for good, and what was left for next time is to buy again. `haveAtHome`
        waits for the inventory. The only write of `bought`; only rows in the basket add to it, so settling again
        adds nothing."""
        changed = False
        for item in items:
            item = shown.get(item.id)
            if item is None:
                continue
            if item.status == IN_BASKET:
                # What is in the basket is bought (#80): `bought` is the part of `settled` that was not found at home.
                await self._repo.update_item(
                    household.id,
                    item.id,
                    settled=item.settled + item.amount,
                    bought=item.bought + item.amount,
                    status=TO_BUY,
                    at_home_amount=None,
                )
            elif item.status == NEXT_TIME:
                await self._repo.update_item(household.id, item.id, status=TO_BUY)
            else:
                continue
            changed = True
        return changed

    async def confirm_inventory(self, household: Household) -> list[ShoppingList]:
        """On every list: what is at home leaves for good, a part at home is taken off the amount for good."""
        lists = await self._repo.lock_lists(household.id)
        changed = False
        for item in await self._repo.items(household.id, [stored.id for stored in lists]):
            if not _shown(item):
                continue
            if item.status == HAVE_AT_HOME:
                await self._repo.update_item(
                    household.id, item.id, settled=item.settled + item.amount, status=TO_BUY, at_home_amount=None
                )
            elif item.at_home_amount is not None:
                await self._repo.update_item(
                    household.id,
                    item.id,
                    settled=item.settled + min(item.at_home_amount, item.amount),
                    at_home_amount=None,
                )
            else:
                continue
            changed = True
        if changed:
            self._changes.changed(household.id)
        return await self._models(household.id)

    async def move(self, household: Household, list_id: UUID, item_id: UUID, to_list_id: UUID) -> ShoppingList:
        """Take an item to another list: into the same ingredient's row there when it has one (that row keeps its id,
        the amounts added, the status `toBuy`), else the row itself goes there, with its id. What leaves the source
        stays away when it is rebuilt."""
        lists, items, item = await self._locked(household.id, list_id, item_id, also=to_list_id)
        if to_list_id == list_id:
            raise unprocessable("toListId is the item's own list.", code=ProblemCode.MOVE_TO_SAME_LIST)
        if not any(stored.id == to_list_id for stored in lists):
            raise not_found(NOT_FOUND)
        amount = item.amount
        plain = item.origin == SIDE
        # A previouslyBought row is never merged, and an ordinary row meets only ordinary rows (#80).
        same = (
            None
            if item.ingredient_id is None or item.previously_bought
            else next(
                (
                    row
                    for row in items
                    if row.list_id == to_list_id
                    and row.ingredient_id == item.ingredient_id
                    and (row.origin == SIDE) == plain
                    and not row.previously_bought
                ),
                None,
            )
        )
        if item.ingredient_id is None:
            await self._repo.update_item(household.id, item.id, list_id=to_list_id, status=TO_BUY)
        elif same is not None:
            await self._repo.update_item(
                household.id, item.id, adjust=item.adjust - amount, status=TO_BUY, at_home_amount=None
            )
            home = None
            if same.at_home_amount is not None or item.at_home_amount is not None:
                home = (same.at_home_amount or ZERO) + (item.at_home_amount or ZERO)
            await self._repo.update_item(
                household.id,
                same.id,
                adjust=same.adjust + amount,
                status=TO_BUY,
                at_home_amount=None if plain else home,
            )
        else:
            # The row itself goes to the target with its id, so a change queued for it still finds it. What the plan
            # needs on the source list stays behind as a row of its own that shows nothing.
            await self._repo.update_item(
                household.id,
                item.id,
                list_id=to_list_id,
                planned=ZERO,
                adjust=amount,
                settled=ZERO,
                bought=ZERO,
                used=ZERO,
                status=TO_BUY,
            )
            await self._repo.insert_items(
                household.id,
                [
                    StoredShoppingItem(
                        id=uuid4(),
                        list_id=list_id,
                        ingredient_id=item.ingredient_id,
                        name=item.name,
                        unit=item.unit,
                        store_category_id=item.store_category_id,
                        planned=item.planned,
                        adjust=item.adjust - amount,
                        settled=item.settled,
                        status=TO_BUY,
                        at_home_amount=None,
                        origin=item.origin,
                        bought=item.bought,
                        previously_bought=item.previously_bought,
                        used=item.used,
                    )
                ],
            )
        self._changes.changed(household.id)
        return (await self._models(household.id, [to_list_id]))[0]

    # ───────── Extra items (#78) ─────────

    async def add(self, household: Household, list_id: UUID, body: ExtraItemInput) -> tuple[ShoppingItem, bool]:
        """The item, and whether it was added. An id the household already has, on any list and listed or not, is
        returned as stored, whatever the body or the list say: a replay changes nothing and tells nobody."""
        lists = await self._repo.lock_lists(household.id, {list_id})
        if not lists:
            raise not_found(NOT_FOUND)
        amount, unit = self._extra_amount(body)
        category = body.store_category_id
        if category is not None and not await self._repo.has_store_category(household.id, category):
            raise unprocessable(f"storeCategoryId is not one of the household's store categories: {category}.")
        row = StoredShoppingItem(
            id=body.id,
            list_id=list_id,
            ingredient_id=None,
            name=body.name,
            unit=unit,
            store_category_id=category,
            planned=ZERO,
            adjust=PLAIN_AMOUNT if amount is None else amount,
            settled=ZERO,
            status=TO_BUY,
            at_home_amount=None,
            origin=EXTRA,
        )
        added = await self._repo.add_extra(household.id, row)
        if added:
            self._changes.changed(household.id)
        return await self._item(household.id, body.id), added

    @staticmethod
    def _extra_amount(body: ExtraItemInput) -> tuple[Decimal | None, str | None]:
        if (body.amount is None) != (body.unit is None):
            raise unprocessable("amount and unit must both be given or both be null.")
        if body.amount is None or body.unit is None:
            return None, None
        amount = Decimal(str(body.amount)).quantize(QUANTUM)
        if amount <= 0 or amount >= MAX_AMOUNT:
            raise unprocessable(f"amount must be above 0 and below {MAX_AMOUNT}: {body.amount}.")
        return amount, body.unit.value

    async def remove(self, household: Household, list_id: UUID, item_id: UUID) -> None:
        """Remove a listed extra item. A list left with no extra item and no plan to belong to goes at the next
        rebuild (`sync`)."""
        _, _, item = await self._locked(household.id, list_id, item_id)
        if item.origin != EXTRA:
            raise conflict("Only an extra item can be removed.", code=ProblemCode.NOT_EXTRA_ITEM)
        await self._repo.delete_items(household.id, [item_id])
        self._changes.changed(household.id)
