import type { BaseUnit, StoreCategory } from '@/features/ingredients/api'
import { uncategorised, unitShort } from '@/features/ingredients/labels'
import { formatDay, isoWeek, weekdayShort } from '@/features/plan/dates'
import { t } from '@/lib/i18n'
import type { Shopper, ShoppingItem, ShoppingList } from './api'

const number = new Intl.NumberFormat('sv-SE', {
  maximumFractionDigits: 2
})

/** Rounds up to a multiple of `step`, ignoring float noise. */
function ceilTo(value: number, step: number): number {
  return Math.ceil(Number((value / step).toFixed(6))) * step
}

/**
 * An amount as we'd buy it, rounded up: "450 g", "1,25 kg", "300 ml",
 * "1,5 l", "3 st". Grams and millilitres switch to kg and l from
 * 1000. Under 100 they're whole, under 1000 they round up to tens, and kg
 * and l keep at most two decimals. Pieces are always whole.
 */
export function formatAmount(
  amount: number | null,
  unit: BaseUnit | null
): string {
  if (amount === null || amount <= 0) return ''
  if (unit === 'pieces')
    return `${Math.ceil(amount - 1e-9)} ${unitShort('pieces')}`
  if (unit === null) return number.format(amount)
  const small = amount < 100 ? ceilTo(amount, 1) : ceilTo(amount, 10)
  if (small < 1000) return `${number.format(small)} ${unit}`
  const large = ceilTo(amount / 1000, 0.01)
  return `${number.format(large)} ${unit === 'g' ? 'kg' : 'l'}`
}

/** "lör 19 dec" */
export function formatShoppingDay(day: string): string {
  return `${weekdayShort(day).toLocaleLowerCase('sv')} ${formatDay(day)}`
}

/**
 * "Storhandling", "Veckohandling v. 52" (the week of the shopping day) or, for a
 * list with no plan that holds dry goods too, "Inköp v. 52" (#289).
 */
export function listTitle(list: ShoppingList): string {
  if (list.kind === 'big') return t('shopping.listTitle.big')
  return t(
    list.planId === null
      ? 'shopping.listTitle.noPlan'
      : 'shopping.listTitle.perishables',
    {
      week: isoWeek(list.shoppingDay)
    }
  )
}

/** "Storhandling" or "v. 51", short enough for a button or a tag. */
export function shortListTitle(list: ShoppingList): string {
  return list.kind === 'big'
    ? t('shopping.listTitle.big')
    : t('shopping.listTitle.perishablesShort', {
        week: isoWeek(list.shoppingDay)
      })
}

/**
 * The list to open: the first one with something to buy whose shopping day
 * hasn't passed, else the first with anything to buy, else the first.
 */
export function defaultList(
  lists: ShoppingList[],
  todayDay: string
): ShoppingList | undefined {
  const open = lists.filter((list) => list.items.length > 0)
  return (
    open.find((list) => list.shoppingDay >= todayDay) ?? open[0] ?? lists[0]
  )
}

export type ItemGroup = {
  categoryId: string | null
  category: string
  items: ShoppingItem[]
}

const collator = new Intl.Collator('sv')

function byName(a: ShoppingItem, b: ShoppingItem) {
  return collator.compare(a.name, b.name)
}

export type GroupedItems = {
  /** What's left to buy, under its store category. */
  toBuy: ItemGroup[]
  haveAtHome: ShoppingItem[]
  nextTime: ShoppingItem[]
  inBasket: ShoppingItem[]
}

/**
 * The items still to buy under their store category (categories in the
 * order given, the household's store order (#170); items A–Ö; items with an
 * unknown category last), and the others by status, each A–Ö.
 */
export function groupItems(
  items: ShoppingItem[],
  categories: StoreCategory[]
): GroupedItems {
  const sorted = [
    ...items
  ].sort(byName)
  const having = (status: ShoppingItem['status']) =>
    sorted.filter((item) => item.status === status)
  const toBuy = having('toBuy')
  const known = new Set(categories.map((category) => category.id))
  const groups: ItemGroup[] = categories.map((category) => ({
    categoryId: category.id,
    category: category.name,
    items: toBuy.filter((item) => item.storeCategoryId === category.id)
  }))
  groups.push({
    categoryId: null,
    category: uncategorised(),
    items: toBuy.filter(
      (item) =>
        item.storeCategoryId === null || !known.has(item.storeCategoryId)
    )
  })
  return {
    toBuy: groups.filter((group) => group.items.length > 0),
    haveAtHome: having('haveAtHome'),
    nextTime: having('nextTime'),
    inBasket: having('inBasket')
  }
}

/** "Anna", "Anna och Erik", "Anna, Erik och Bo"; "Någon" for no name (#168, #311). */
export function formatNames(shoppers: Shopper[]): string {
  // A member whose first name isn't known has an empty name.
  const names = shoppers.map((shopper) =>
    shopper.name.trim() === '' ? t('shopping.someone') : shopper.name
  )
  if (names.length <= 1) return names.join('')
  return t('shopping.namesJoined', {
    first: names.slice(0, -1).join(', '),
    last: names[names.length - 1]
  })
}

/** The members other than `me` still shopping a list (#168). */
export function othersShopping(
  list: ShoppingList,
  me: string | undefined
): Shopper[] {
  return list.stillShopping.filter((shopper) => shopper.memberId !== me)
}

/** How many items are still to buy. */
export function leftToBuy(list: ShoppingList): number {
  return list.items.filter((item) => item.status === 'toBuy').length
}

/**
 * What a list's card says: what's left, or why there's nothing to buy.
 */
export function listState(list: ShoppingList): string {
  if (list.items.length === 0) {
    return list.finished
      ? t('shopping.listState.finished')
      : t('shopping.listState.empty')
  }
  return t('shopping.listState.left', {
    items: leftToBuy(list)
  })
}

/** One item on one list, for an inventory row that adds several up. */
export type InventoryEntry = {
  list: ShoppingList
  item: ShoppingItem
}

/**
 * An ingredient in the inventory: its items on every list added up, so
 * something bought four weeks in a row is one row with the total.
 */
export type InventoryRow = {
  key: string
  name: string
  unit: ShoppingItem['unit']
  storeCategoryId: string | null
  /** The total on every list; null when none of them has an amount. */
  amount: number | null
  /** The part of `amount` found at home, or null. */
  atHomeAmount: number | null
  /** Every list's item, in shopping-day order. */
  entries: InventoryEntry[]
}

export type InventoryGroup = {
  categoryId: string | null
  category: string
  rows: InventoryRow[]
}

function addUp(values: (number | null)[]): number | null {
  return values.every((value) => value === null)
    ? null
    : values.reduce<number>((total, value) => total + (value ?? 0), 0)
}

function rowsOf(entries: InventoryEntry[]): InventoryRow[] {
  const rows = new Map<string, InventoryEntry[]>()
  for (const entry of entries) {
    const { item } = entry
    // A previously bought row stays apart, so it can be checked and ticked
    // as at home on its own (#80).
    const key = `${item.ingredientId ?? `text:${item.name}`}|${item.unit}${item.previouslyBought ? '|bought' : ''}`
    rows.set(key, [
      ...(rows.get(key) ?? []),
      entry
    ])
  }
  return [
    ...rows
  ]
    .map(([key, group]) => ({
      key,
      name: group[0].item.name,
      unit: group[0].item.unit,
      storeCategoryId: group[0].item.storeCategoryId,
      amount: addUp(group.map((entry) => entry.item.amount)),
      atHomeAmount: addUp(group.map((entry) => entry.item.atHomeAmount)),
      entries: group
    }))
    .sort((a, b) => collator.compare(a.name, b.name))
}

/**
 * The inventory of every list at once: what's to buy, one row per
 * ingredient under its store category (in the order given), and what's all
 * at home. Items in
 * the basket or left for next time are the shop's, not the inventory's.
 */
export function inventoryRows(
  lists: ShoppingList[],
  categories: StoreCategory[]
): {
  toBuy: InventoryGroup[]
  haveAtHome: InventoryRow[]
} {
  const entries = (status: ShoppingItem['status']) =>
    lists.flatMap((list) =>
      list.items
        .filter((item) => item.status === status)
        .map((item) => ({
          list,
          item
        }))
    )
  const toBuy = rowsOf(entries('toBuy'))
  const known = new Set(categories.map((category) => category.id))
  const groups: InventoryGroup[] = categories.map((category) => ({
    categoryId: category.id,
    category: category.name,
    rows: toBuy.filter((row) => row.storeCategoryId === category.id)
  }))
  groups.push({
    categoryId: null,
    category: uncategorised(),
    rows: toBuy.filter(
      (row) => row.storeCategoryId === null || !known.has(row.storeCategoryId)
    )
  })
  return {
    toBuy: groups.filter((group) => group.rows.length > 0),
    haveAtHome: rowsOf(entries('haveAtHome'))
  }
}

/**
 * Shares an amount found at home out over a row's items, the earliest
 * shopping day first: 800 g of pasta covers the big shop's 600 g and 200 g
 * of the next week's. Returns each item's new at-home amount (null for
 * none), for the items whose amount changes.
 */
export function shareAtHome(
  row: InventoryRow,
  total: number | null
): {
  entry: InventoryEntry
  amount: number | null
}[] {
  let left = total ?? 0
  return row.entries.flatMap((entry) => {
    const share = Math.min(left, entry.item.amount ?? 0)
    left -= share
    const amount = share > 0 ? share : null
    return amount === entry.item.atHomeAmount
      ? []
      : [
          {
            entry,
            amount
          }
        ]
  })
}
