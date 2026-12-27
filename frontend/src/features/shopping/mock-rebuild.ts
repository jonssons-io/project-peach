// How the mock updates the shopping lists when the plan changes: the
// contract's "After shopping" rules (`ShoppingList`, `ShoppingItem`,
// `UnusedBought` in backend/openapi/peach.yaml, #80), done in memory.
//
// The mock keeps a ledger per list and ingredient: what was bought (in the
// basket when the shop was finished), what the inventory took off as at
// home, what was moved in or out, and what is used up since. A plan change, a
// pack put in the freezer or a new day builds the lists again from the
// dinners from today on (the target) and then:
// - What is eaten or in the freezer by now is used up (`countUsedUp`, #395):
//   it no longer counts as bought or at home, so it hides no later need.
// - A list already shopped keeps its rows. What its dinners now need beyond
//   them goes back onto it as rows to buy, since those dinners are still in
//   its week (#81 review). What they need less of comes
//   off its remaining rows first; the rest of it, up to what was bought, is
//   bought and spare.
// - A list that hasn't been shopped gets its rows set to the target, less
//   what's still at home or moved. Surviving rows keep their id, status and
//   at-home amount; rows no longer needed are removed; free-text items are
//   left alone.
// - Spare fresh goods that a later list needs (a dinner moved to a later
//   week) may go stale before then. They go on that list as their own row,
//   marked `previouslyBought`, so the household can check them and tick the
//   row as at home in the inventory if they keep (#81 review, 12 Dec 2026).
//   Dry and frozen goods keep, so they're neither listed nor moved.
// - Spare goods no list needs are bought and unused.
// - A plain side without an amount counts one for each dinner that has it, and
//   its row shows while any of them isn't covered.
// Finding a previously bought row at home, or buying it again, settles that
// much of the spare.
import { stableId } from '@/api/mock-ids'
import type { BaseUnit } from '@/features/ingredients/api'
import type { UnusedBoughtItem } from '@/features/plan/unused-bought'
import type { ShoppingItem, ShoppingList, ShoppingOp } from './api'
import { amountToBuy, completesShop } from './ops'

const EPSILON = 1e-6

type Amounts = Map<string, number>

/**
 * What each day needs from a list, less what the freezer covers: per
 * ingredient, or per `plainKey` for a side without an amount.
 */
export type DayNeeds = Map<string, Map<string, number>>

export type ListLedger = {
  bought: Amounts
  atHome: Amounts
  /** What is gone of the two: eaten, or in the freezer as a pack (#395). */
  used: Amounts
  /** What each day needed as of the last rebuild. */
  needs: DayNeeds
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
      used: new Map(),
      needs: new Map(),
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

const PLAIN = ':side'

/** The ledger's key for an ingredient as a plain side without an amount. */
export function plainKey(ingredientId: string): string {
  return `${ingredientId}${PLAIN}`
}

export function isPlainKey(key: string): boolean {
  return key.endsWith(PLAIN)
}

/** The ingredient of a ledger key, plain or not. */
export function ingredientOf(key: string): string {
  return isPlainKey(key) ? key.slice(0, -PLAIN.length) : key
}

const isPlainRow = (item: ShoppingItem) =>
  item.ingredientId !== null && item.amount === null

/** Rounded as the lists' amounts are. */
export function rounded(amount: number): number {
  return Math.round(amount * 10_000) / 10_000
}

/** What the days need together, from `firstDay` on. */
export function totalNeed(
  days: Map<string, number> | undefined,
  firstDay = ''
): number {
  let total = 0
  for (const [day, amount] of days ?? []) if (day >= firstDay) total += amount
  return rounded(total)
}

/** What was bought or found at home, and isn't used up. */
function stillThere(own: ListLedger, key: string) {
  const bought = own.bought.get(key) ?? 0
  const left = bought + (own.atHome.get(key) ?? 0) - (own.used.get(key) ?? 0)
  return {
    left,
    // What was found at home is used up first.
    bought: Math.max(Math.min(bought, left), 0)
  }
}

/** What a list lacks of an ingredient when its dinners need `need`. */
function lacks(own: ListLedger, key: string, need: number): number {
  return need + (own.moved.get(key) ?? 0) - stillThere(own, key).left
}

/** How many dinners' plain side a row stands for. */
function plainShown(own: ListLedger, ingredientId: string): number {
  const key = plainKey(ingredientId)
  return Math.max(lacks(own, key, totalNeed(own.needs.get(key))), 1)
}

/**
 * Uses up what is eaten or in the freezer by now (#395), then stores what
 * each day needs from now on, so that a passed day counts once. `needs` and
 * `frozen` are per list id: what its days from today on need, and what the
 * packs no rebuild has counted yet cover of that. `free` is what no dinner
 * takes of those packs.
 */
export function countUsedUp({
  ledger,
  lists,
  needs,
  frozen,
  free,
  today
}: {
  ledger: Ledger
  /** As the last rebuild left them. */
  lists: ShoppingList[]
  needs: Map<string, DayNeeds>
  frozen: Map<string, Amounts>
  free: Amounts
  today: string
}): void {
  const inOrder = [
    ...lists
  ].sort((a, b) => a.shoppingDay.localeCompare(b.shoppingDay))

  /** Uses up to `amount` of what the list has. Returns what it used. */
  const take = (own: ListLedger, key: string, amount: number) => {
    // What was moved to another list is bought there.
    const has =
      stillThere(own, key).left + Math.max(-(own.moved.get(key) ?? 0), 0)
    const used = Math.max(Math.min(amount, has), 0)
    if (used > 0) add(own.used, key, used)
    return used
  }

  // What each list had left over for the later ones, before this.
  const settled = new Map(ledger.settled)
  const leftOver = new Map<string, Amounts>()
  for (const list of inOrder) {
    const own = entry(ledger, list.id)
    const left: Amounts = new Map()
    for (const key of own.bought.keys()) {
      const extra = Math.min(
        -lacks(own, key, totalNeed(own.needs.get(key))),
        stillThere(own, key).bought
      )
      if (extra <= EPSILON) continue
      const resolved = Math.min(settled.get(key) ?? 0, extra)
      add(settled, key, -resolved)
      left.set(key, extra - resolved)
    }
    leftOver.set(list.id, left)
  }

  for (const list of inOrder) {
    const own = entry(ledger, list.id)
    for (const [key, days] of own.needs) {
      let rest = totalNeed(days) - totalNeed(days, today)
      if (rest <= EPSILON) continue
      // The goods from an earlier shop go first, from the list they were
      // bought on.
      const carried = list.items
        .filter((item) => item.previouslyBought && item.ingredientId === key)
        .reduce((sum, item) => sum + (item.amount ?? 0), 0)
      let old = Math.min(rest, carried)
      rest -= old
      for (const source of inOrder) {
        if (source.shoppingDay >= list.shoppingDay) break
        const left = leftOver.get(source.id)
        const part = Math.min(old, left?.get(key) ?? 0)
        if (!left || part <= 0) continue
        take(entry(ledger, source.id), key, part)
        add(left, key, -part)
        old -= part
      }
      take(own, key, rest)
    }
  }

  // A pack takes what it covers from its dinner's own list, and the rest
  // from what is left over on any list.
  const spare = new Map(free)
  for (const [listId, amounts] of frozen) {
    for (const [key, amount] of amounts) {
      add(spare, key, amount - take(entry(ledger, listId), key, amount))
    }
  }
  for (const list of inOrder) {
    const own = entry(ledger, list.id)
    for (const [key, amount] of spare) {
      const extra = -lacks(own, key, totalNeed(needs.get(list.id)?.get(key)))
      if (amount <= EPSILON || extra <= EPSILON) continue
      add(spare, key, -take(own, key, Math.min(amount, extra)))
    }
  }

  for (const listId of new Set([
    ...ledger.lists.keys(),
    ...needs.keys()
  ])) {
    entry(ledger, listId).needs = needs.get(listId) ?? new Map()
  }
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
        if (!item.ingredientId) continue
        const own = entry(ledger, list.id)
        if (item.amount === null) {
          if (item.status === 'haveAtHome') {
            add(
              own.atHome,
              plainKey(item.ingredientId),
              plainShown(own, item.ingredientId)
            )
          }
          continue
        }
        const atHome =
          item.status === 'haveAtHome'
            ? item.amount
            : Math.min(item.atHomeAmount ?? 0, item.amount)
        if (atHome <= 0) continue
        add(own.atHome, item.ingredientId, atHome)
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
      if (item.amount === null) {
        add(
          own.bought,
          plainKey(item.ingredientId),
          plainShown(own, item.ingredientId)
        )
        continue
      }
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
  if (!item?.ingredientId) return
  const from = entry(ledger, list.id)
  const key =
    item.amount === null ? plainKey(item.ingredientId) : item.ingredientId
  const amount = item.amount ?? plainShown(from, item.ingredientId)
  add(from.moved, key, -amount)
  add(entry(ledger, op.toListId).moved, key, amount)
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

/**
 * Sets the rows without an amount (#289): one for each plain side that more
 * dinners have than what was bought or found at home covers. A row that is
 * still there keeps its id and status.
 */
function setPlainRows(
  list: ShoppingList,
  target: ShoppingList | undefined,
  own: ListLedger
): ShoppingList {
  const shows = (item: ShoppingItem) => {
    const key = plainKey(item.ingredientId ?? '')
    return lacks(own, key, totalNeed(own.needs.get(key))) > EPSILON
  }
  const kept = list.items.filter((item) => !isPlainRow(item) || shows(item))
  const added = (target?.items ?? []).filter(
    (item) =>
      isPlainRow(item) &&
      shows(item) &&
      !kept.some(
        (row) => isPlainRow(row) && row.ingredientId === item.ingredientId
      )
  )
  return {
    ...list,
    finished: list.finished && added.length === 0,
    items: [
      ...kept,
      ...added
    ]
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
    ...lists.map((list) => {
      const built = targetById.get(list.id)
      return {
        ...setPlainRows(list, built, entry(ledger, list.id)),
        // A merged plan is longer.
        ...(built && {
          shoppingDay: built.shoppingDay,
          firstDay: built.firstDay,
          lastDay: built.lastDay
        })
      }
    }),
    ...target.filter((list) => !lists.some((old) => old.id === list.id))
  ].sort((a, b) => a.shoppingDay.localeCompare(b.shoppingDay))

  const stillNeeded = (list: ShoppingList, ingredientId: string) => {
    const needs = ingredientAmounts(targetById.get(list.id)?.items ?? [])
    return lacks(
      entry(ledger, list.id),
      ingredientId,
      needs.get(ingredientId) ?? 0
    )
  }
  const keysOf = (list: ShoppingList) => {
    const own = entry(ledger, list.id)
    return new Set(
      [
        ...ingredientAmounts(targetById.get(list.id)?.items ?? []).keys(),
        ...ingredientAmounts(list.items).keys(),
        ...own.bought.keys(),
        ...own.moved.keys()
      ].filter((key) => !isPlainKey(key))
    )
  }
  const isShopped = (list: ShoppingList) => entry(ledger, list.id).shopped

  // First the lists already shopped: what they now lack goes back on them,
  // and what they have spare is noted.
  const spare: Amounts = new Map()
  const result = all.map((original) => {
    if (!isShopped(original)) return original
    let list = original
    for (const ingredientId of keysOf(list)) {
      const rows = ingredientAmounts(list.items).get(ingredientId) ?? 0
      const diff = stillNeeded(list, ingredientId) - rows
      if (diff > EPSILON) {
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
      }
      if (diff < -EPSILON) {
        const trimmed = trimRows(list, ingredientId, -diff)
        list = trimmed.list
        const { bought } = stillThere(entry(ledger, list.id), ingredientId)
        const extra = Math.min(trimmed.left, bought)
        if (extra > EPSILON) add(spare, ingredientId, extra)
      }
    }
    // Shopped, and nothing added since is left to buy: it's done again.
    if (list.items.length === 0) {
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
  // on them as previously bought rows, unless their day has passed.
  const mayGoStale: Amounts = new Map()
  result.forEach((original, index) => {
    if (isShopped(original)) return
    let list = original
    for (const ingredientId of keysOf(list)) {
      const amount = stillNeeded(list, ingredientId)
      const reuse =
        isFresh(ingredientId) && list.shoppingDay >= today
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
