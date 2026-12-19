// How the mock updates the shopping lists when the plan changes: the
// contract's "After shopping" rules (`ShoppingList`, `ShoppingItem`,
// `UnusedBought` in backend/openapi/peach.yaml, #80), done in memory.
//
// The mock keeps a ledger per list and ingredient: what was bought (in the
// basket when the shop was finished), what the inventory took off as at
// home, and what was moved in or out. A plan change builds the lists again
// from the plan (the target) and then:
// - A list already shopped keeps its rows. What its dinners now need beyond
//   them goes back onto it as rows to buy, since those dinners are still in
//   its week (#81 review). What they need less of comes
//   off its remaining rows first; the rest of it, up to what was bought, is
//   bought and spare.
// - A list still to shop (its day is today or later, and it hasn't been
//   finished) gets its rows set to the target, less what's bought, at home
//   or moved. Surviving rows keep their id, status and at-home amount; rows
//   no longer needed are removed; free-text items are left alone.
// - Spare fresh goods that a later list needs (a dinner moved to a later
//   week) may go stale before then. They go on that list as their own row,
//   marked `previouslyBought`, so the household can check them and tick the
//   row as at home in the inventory if they keep (#81 review, 12 Dec 2026).
//   Dry and frozen goods keep, so they're neither listed nor moved.
// - Spare goods no list needs are bought and unused.
// Finding a previously bought row at home, or buying it again, settles that
// much of the spare.
import { stableId } from '@/api/mock-ids'
import type { BaseUnit } from '@/features/ingredients/api'
import type { UnusedBoughtItem } from '@/features/plan/unused-bought'
import type { ShoppingItem, ShoppingList, ShoppingOp } from './api'
import { amountToBuy, completesShop } from './ops'

const EPSILON = 1e-6

type Amounts = Map<string, number>

export type ListLedger = {
  bought: Amounts
  atHome: Amounts
  /** Net amount moved onto the list from others (negative: moved off). */
  moved: Amounts
  /** True once a shop of the list was finished. */
  shopped: boolean
}

export type Ledger = {
  /** Per list id. */
  lists: Map<string, ListLedger>
  /** Spare bought goods settled: their previously-bought row was resolved. */
  settled: Amounts
}

export function newLedger(): Ledger {
  return {
    lists: new Map(),
    settled: new Map()
  }
}

function entry(ledger: Ledger, listId: string): ListLedger {
  let found = ledger.lists.get(listId)
  if (!found) {
    found = {
      bought: new Map(),
      atHome: new Map(),
      moved: new Map(),
      shopped: false
    }
    ledger.lists.set(listId, found)
  }
  return found
}

function add(amounts: Amounts, key: string, amount: number) {
  amounts.set(key, (amounts.get(key) ?? 0) + amount)
}

/** Records what a change does to the ledger, before it's applied. */
export function recordOp(
  ledger: Ledger,
  lists: ShoppingList[],
  op: ShoppingOp
): void {
  if (op.type === 'confirmInventory') {
    for (const list of lists) {
      for (const item of list.items) {
        if (!item.ingredientId || item.amount === null) continue
        const atHome =
          item.status === 'haveAtHome'
            ? item.amount
            : Math.min(item.atHomeAmount ?? 0, item.amount)
        if (atHome <= 0) continue
        add(entry(ledger, list.id).atHome, item.ingredientId, atHome)
        if (item.previouslyBought) {
          add(ledger.settled, item.ingredientId, atHome)
        }
      }
    }
    return
  }
  const list = lists.find((candidate) => candidate.id === op.listId)
  if (!list) return
  if (op.type === 'finish') {
    // Bought only when the shared basket is finished (#168).
    if (!completesShop(list, op)) return
    const basket = new Set(op.inBasket)
    const own = entry(ledger, list.id)
    own.shopped = true
    for (const item of list.items) {
      const inBasket = item.status === 'inBasket' || basket.has(item.id)
      if (!inBasket || !item.ingredientId) continue
      const bought = amountToBuy(item) ?? 0
      add(own.bought, item.ingredientId, bought)
      // What was found at home of a bought row is gone from the list too.
      add(own.atHome, item.ingredientId, item.atHomeAmount ?? 0)
      if (item.previouslyBought) {
        add(ledger.settled, item.ingredientId, item.amount ?? 0)
      }
    }
    return
  }
  if (op.type !== 'move') return
  const item = list.items.find((candidate) => candidate.id === op.itemId)
  if (!item?.ingredientId || item.amount === null) return
  add(entry(ledger, list.id).moved, item.ingredientId, -item.amount)
  add(entry(ledger, op.toListId).moved, item.ingredientId, item.amount)
}

type Meta = Pick<ShoppingItem, 'name' | 'unit' | 'storeCategoryId'>

function ingredientAmounts(items: ShoppingItem[]): Amounts {
  const amounts: Amounts = new Map()
  for (const item of items) {
    if (item.ingredientId && item.amount !== null) {
      add(amounts, item.ingredientId, item.amount)
    }
  }
  return amounts
}

/**
 * Sets a list's rows for one ingredient, the ordinary ones or the
 * previously bought ones, to `amount`, keeping the first such row.
 */
function setRows(
  list: ShoppingList,
  ingredientId: string,
  amount: number,
  meta: Meta | undefined,
  previouslyBought: boolean
): ShoppingList {
  const matches = (item: ShoppingItem) =>
    item.ingredientId === ingredientId &&
    item.previouslyBought === previouslyBought
  const rows = list.items.filter(matches)
  if (amount <= EPSILON) {
    if (rows.length === 0) return list
    return {
      ...list,
      items: list.items.filter((item) => !matches(item))
    }
  }
  if (rows.length === 0) {
    if (!meta) return list
    return {
      ...list,
      finished: false,
      items: [
        ...list.items,
        {
          id: stableId(
            `${list.id}-${ingredientId}${previouslyBought ? '-bought' : ''}`
          ),
          ingredientId,
          ...meta,
          amount,
          status: 'toBuy',
          atHomeAmount: null,
          previouslyBought
        }
      ]
    }
  }
  const [kept] = rows
  if (rows.length === 1 && Math.abs((kept.amount ?? 0) - amount) <= EPSILON) {
    return list
  }
  return {
    ...list,
    items: list.items.flatMap((item) => {
      if (!matches(item))
        return [
          item
        ]
      if (item !== kept) return []
      return [
        {
          ...item,
          amount,
          atHomeAmount:
            item.atHomeAmount === null
              ? null
              : Math.min(item.atHomeAmount, amount)
        }
      ]
    })
  }
}

/** Takes `surplus` off a shopped list's remaining rows. Returns what's left. */
function trimRows(
  list: ShoppingList,
  ingredientId: string,
  surplus: number
): {
  list: ShoppingList
  left: number
} {
  let left = surplus
  const items = list.items.flatMap((item) => {
    if (
      left <= EPSILON ||
      item.ingredientId !== ingredientId ||
      item.amount === null ||
      item.status === 'inBasket'
    ) {
      return [
        item
      ]
    }
    const taken = Math.min(item.amount, left)
    left -= taken
    const amount = item.amount - taken
    return amount <= EPSILON
      ? []
      : [
          {
            ...item,
            amount,
            atHomeAmount:
              item.atHomeAmount === null
                ? null
                : Math.min(item.atHomeAmount, amount)
          }
        ]
  })
  return {
    list: {
      ...list,
      items
    },
    left
  }
}

export type Rebuilt = {
  lists: ShoppingList[]
  /** Bought and no longer needed, per ingredient, over every list. */
  unused: Amounts
  /** Bought fresh goods needed later, which may go stale before then. */
  mayGoStale: Amounts
}

/**
 * The lists after a plan change: `target` is the lists built from the new
 * plan, matched to `lists` by id. Lists are never removed.
 */
export function rebuildLists({
  lists,
  target,
  ledger,
  today,
  isFresh
}: {
  lists: ShoppingList[]
  target: ShoppingList[]
  ledger: Ledger
  today: string
  isFresh: (ingredientId: string) => boolean
}): Rebuilt {
  const meta = new Map<string, Meta>()
  for (const list of [
    ...lists,
    ...target
  ]) {
    for (const item of list.items) {
      if (item.ingredientId) {
        meta.set(item.ingredientId, {
          name: item.name,
          unit: item.unit as BaseUnit | null,
          storeCategoryId: item.storeCategoryId
        })
      }
    }
  }
  const targetById = new Map(
    target.map((list) => [
      list.id,
      list
    ])
  )
  const all = [
    ...lists,
    ...target.filter((list) => !lists.some((old) => old.id === list.id))
  ].sort((a, b) => a.shoppingDay.localeCompare(b.shoppingDay))

  const stillNeeded = (list: ShoppingList, ingredientId: string) => {
    const own = entry(ledger, list.id)
    const needs = ingredientAmounts(targetById.get(list.id)?.items ?? [])
    return (
      (needs.get(ingredientId) ?? 0) +
      (own.moved.get(ingredientId) ?? 0) -
      (own.bought.get(ingredientId) ?? 0) -
      (own.atHome.get(ingredientId) ?? 0)
    )
  }
  const keysOf = (list: ShoppingList) => {
    const own = entry(ledger, list.id)
    return new Set([
      ...ingredientAmounts(targetById.get(list.id)?.items ?? []).keys(),
      ...ingredientAmounts(list.items).keys(),
      ...own.bought.keys(),
      ...own.moved.keys()
    ])
  }
  const isOpen = (list: ShoppingList) =>
    !entry(ledger, list.id).shopped && list.shoppingDay >= today

  // First the lists already shopped: what they now lack is carried to the
  // next list still to shop, and what they have spare is noted.
  const carryInto = new Map<string, Amounts>()
  const spare: Amounts = new Map()
  let carry: Amounts = new Map()
  const result = all.map((original) => {
    if (isOpen(original)) {
      carryInto.set(original.id, carry)
      carry = new Map()
      return original
    }
    let list = original
    for (const ingredientId of keysOf(list)) {
      const rows = ingredientAmounts(list.items).get(ingredientId) ?? 0
      const diff = stillNeeded(list, ingredientId) - rows
      if (diff > EPSILON && entry(ledger, list.id).shopped) {
        // Its dinners are still that week: what they lack goes back on it.
        const ordinary =
          ingredientAmounts(
            list.items.filter((item) => !item.previouslyBought)
          ).get(ingredientId) ?? 0
        list = setRows(
          list,
          ingredientId,
          ordinary + diff,
          meta.get(ingredientId),
          false
        )
      } else if (diff > EPSILON) {
        add(carry, ingredientId, diff)
      }
      if (diff < -EPSILON) {
        const trimmed = trimRows(list, ingredientId, -diff)
        list = trimmed.list
        const bought = entry(ledger, list.id).bought.get(ingredientId) ?? 0
        const extra = Math.min(trimmed.left, bought)
        if (extra > EPSILON) add(spare, ingredientId, extra)
      }
    }
    // Shopped, and nothing added since is left to buy: it's done again.
    if (entry(ledger, list.id).shopped && list.items.length === 0) {
      return {
        ...list,
        finished: true
      }
    }
    return list
  })
  for (const [ingredientId, amount] of ledger.settled) {
    add(spare, ingredientId, -amount)
  }

  // Then the lists still to shop, in order. Spare fresh goods they need go
  // on them as previously bought rows.
  const mayGoStale: Amounts = new Map()
  result.forEach((original, index) => {
    const carried = carryInto.get(original.id)
    if (!carried) return
    let list = original
    for (const ingredientId of new Set([
      ...keysOf(list),
      ...carried.keys()
    ])) {
      const amount =
        stillNeeded(list, ingredientId) + (carried.get(ingredientId) ?? 0)
      const reuse = isFresh(ingredientId)
        ? Math.max(Math.min(spare.get(ingredientId) ?? 0, amount), 0)
        : 0
      if (reuse > EPSILON) {
        add(spare, ingredientId, -reuse)
        add(mayGoStale, ingredientId, reuse)
      }
      const known = meta.get(ingredientId)
      list = setRows(list, ingredientId, amount - reuse, known, false)
      list = setRows(list, ingredientId, reuse, known, true)
    }
    result[index] = list
  })

  // Needed after the last list was shopped: it goes on the last list.
  if (carry.size > 0 && result.length > 0) {
    let last = result[result.length - 1]
    for (const [ingredientId, amount] of carry) {
      const rows = ingredientAmounts(
        last.items.filter((item) => !item.previouslyBought)
      ).get(ingredientId)
      last = setRows(
        last,
        ingredientId,
        (rows ?? 0) + amount,
        meta.get(ingredientId),
        false
      )
    }
    result[result.length - 1] = last
  }

  const unused: Amounts = new Map()
  for (const [ingredientId, amount] of spare) {
    if (amount > EPSILON) unused.set(ingredientId, amount)
  }
  return {
    lists: result,
    unused,
    mayGoStale
  }
}

/** What there's more of now than before, as the warning lists it. */
export function newlyAdded(
  before: Amounts,
  after: Amounts,
  meta: (ingredientId: string) => Meta | undefined
): UnusedBoughtItem[] {
  const items: UnusedBoughtItem[] = []
  for (const [ingredientId, amount] of after) {
    const more = amount - (before.get(ingredientId) ?? 0)
    const known = meta(ingredientId)
    if (more > EPSILON && known?.unit) {
      items.push({
        ingredientId,
        name: known.name,
        amount: more,
        unit: known.unit
      })
    }
  }
  return items.sort((a, b) => a.name.localeCompare(b.name, 'sv'))
}
