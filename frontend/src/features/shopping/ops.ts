// What each change to the shopping lists does, as plain functions. The UI
// uses them to show changes that are still on their way to the server (or
// waiting for the signal), and the provisional mock uses them as its rules.
// TODO(#76): the backend owns these rules; keep this in step with it.
import type { ItemStatus, ShoppingItem, ShoppingList, ShoppingOp } from './api'

function withStatus(item: ShoppingItem, status: ItemStatus): ShoppingItem {
  return item.status === status
    ? item
    : {
        ...item,
        status
      }
}

function sum(a: number | null, b: number | null): number | null {
  return a === null && b === null ? null : (a ?? 0) + (b ?? 0)
}

/** What's still to buy of an item: its amount less what's at home. */
export function amountToBuy(item: ShoppingItem): number | null {
  if (item.amount === null) return null
  return Math.max(item.amount - (item.atHomeAmount ?? 0), 0)
}

/** Adds an item to a list, merging it into the same ingredient's row. */
function addTo(list: ShoppingList, moved: ShoppingItem): ShoppingList {
  const same =
    moved.ingredientId === null
      ? undefined
      : list.items.find(
          (item) =>
            item.ingredientId === moved.ingredientId &&
            item.unit === moved.unit &&
            // A previously bought row stays its own row (#81).
            (item.previouslyBought ?? false) ===
              (moved.previouslyBought ?? false)
        )
  if (!same) {
    return {
      ...list,
      finished: false,
      items: [
        ...list.items,
        withStatus(moved, 'toBuy')
      ]
    }
  }
  return {
    ...list,
    finished: false,
    items: list.items.map((item) =>
      item === same
        ? {
            ...item,
            amount: sum(item.amount, moved.amount),
            atHomeAmount: sum(item.atHomeAmount, moved.atHomeAmount),
            status: 'toBuy'
          }
        : item
    )
  }
}

/** A list emptied by shopping or the inventory is finished, not just empty. */
function finishedIfEmptied(
  list: ShoppingList,
  items: ShoppingItem[]
): ShoppingList {
  return {
    ...list,
    items,
    finished: list.finished || (list.items.length > 0 && items.length === 0)
  }
}

/** Takes what was found at home off the list for good. */
function confirmInventory(list: ShoppingList): ShoppingList {
  const items = list.items.flatMap((item): ShoppingItem[] => {
    if (item.status === 'haveAtHome') return []
    if (item.atHomeAmount === null) {
      return [
        item
      ]
    }
    const left = amountToBuy(item)
    return left === 0
      ? []
      : [
          {
            ...item,
            amount: left,
            atHomeAmount: null
          }
        ]
  })
  return finishedIfEmptied(list, items)
}

function applyToList(list: ShoppingList, op: ShoppingOp): ShoppingList {
  switch (op.type) {
    case 'status':
      return {
        ...list,
        items: list.items.map((item) =>
          item.id === op.itemId ? withStatus(item, op.status) : item
        )
      }
    case 'atHome':
      return {
        ...list,
        items: list.items.map((item) =>
          item.id === op.itemId
            ? {
                ...item,
                atHomeAmount: op.amount
              }
            : item
        )
      }
    case 'confirmInventory':
      return confirmInventory(list)
    case 'finish':
      return finishedIfEmptied(
        list,
        list.items
          .filter((item) => item.status !== 'inBasket')
          .map((item) =>
            item.status === 'nextTime' ? withStatus(item, 'toBuy') : item
          )
      )
    case 'add':
      // The same id again (a change sent twice) changes nothing.
      return list.items.some((item) => item.id === op.item.id)
        ? list
        : {
            ...list,
            finished: false,
            items: [
              ...list.items,
              {
                ...op.item,
                ingredientId: null,
                status: 'toBuy',
                atHomeAmount: null
              }
            ]
          }
    case 'remove':
      // Only free-text items can be removed. A list emptied this way isn't
      // finished: nothing was bought.
      return {
        ...list,
        items: list.items.filter(
          (item) => item.id !== op.itemId || item.ingredientId !== null
        )
      }
    case 'move':
      return {
        ...list,
        items: list.items.filter((item) => item.id !== op.itemId)
      }
  }
}

/**
 * The lists after one change. Lists are never removed: one with nothing
 * left on it stays, as finished, so every shopping day of the plan shows.
 */
export function applyOp(lists: ShoppingList[], op: ShoppingOp): ShoppingList[] {
  if (op.type === 'confirmInventory') return lists.map(confirmInventory)
  const source = lists.find((list) => list.id === op.listId)
  if (!source) return lists
  if (op.type === 'move') {
    const moved = source.items.find((item) => item.id === op.itemId)
    const target = lists.find((list) => list.id === op.toListId)
    if (!moved || !target || target === source) return lists
    return lists.map((list) => {
      if (list === source) return applyToList(list, op)
      if (list === target) return addTo(list, moved)
      return list
    })
  }
  return lists.map((list) => (list === source ? applyToList(list, op) : list))
}

/** The lists after every change in order, e.g. those not yet sent. */
export function applyOps(
  lists: ShoppingList[],
  ops: ShoppingOp[]
): ShoppingList[] {
  return ops.reduce(applyOp, lists)
}
