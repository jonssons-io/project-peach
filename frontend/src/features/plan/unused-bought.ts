// PROVISIONAL (#81): the warning about bought ingredients a plan edit leaves
// unused. #80 publishes it; until then it's assumed as posted on #80:
// every request that changes the confirmed plan's dinners (swap, re-roll,
// placing a dinner, confirming a draft into it, and adding, changing or
// removing an event) answers with `unusedBought`, null when nothing bought
// is left over. It's only in the answer to the change: GET never has it.
// TODO(#80): use the generated type once the contract is merged.
import { useSyncExternalStore } from 'react'
import type { BaseUnit } from '@/features/ingredients/api'
import { formatAmount } from '@/features/shopping/labels'
import { formatDay, weekdayShort } from './dates'

/** An ingredient that was bought and that no planned dinner needs now. */
export type UnusedBoughtItem = {
  ingredientId: string
  name: string
  /** How much of what was bought is left over, in `unit`. */
  amount: number
  unit: BaseUnit
}

/**
 * What a change left over: the bought ingredients no dinner needs any more,
 * and the dinners the change dropped that they were bought for. And, from
 * #81's review, bought fresh goods a moved dinner now needs later, which may
 * go stale before then: they're back on that week's list, marked as bought
 * before. Dry and frozen goods keep, so a moved dinner never lists them.
 */
export type UnusedBought = {
  droppedDinners: {
    date: string
    recipeId: string
  }[]
  items: UnusedBoughtItem[]
  movedDinners: {
    recipeId: string
    from: string
    to: string
  }[]
  mayGoStale: UnusedBoughtItem[]
}

/** The answer to a change, carrying the warning (#81). */
export type WithUnusedBought<T> = T & {
  unusedBought?: UnusedBought | null
}

// The warning is shown once, after the change, until it's closed (decided
// with the user, 12 Dec 2026). It lives in memory only: a reload or another
// phone doesn't show it.
let shown: UnusedBought | null = null
const listeners = new Set<() => void>()

function set(next: UnusedBought | null) {
  shown = next
  for (const listener of listeners) listener()
}

/**
 * Shows the warning a change answered with. A change of the confirmed plan
 * without a warning hides the last one, which may no longer be true. An
 * answer without the field (a draft edit, an older backend) changes nothing.
 */
export function reportUnusedBought(
  answer: WithUnusedBought<object> | undefined | null
) {
  if (!answer || !('unusedBought' in answer)) return
  const warning = answer.unusedBought ?? null
  set(warning && hasWarning(warning) ? warning : null)
}

function hasWarning(warning: UnusedBought): boolean {
  return warning.items.length > 0 || (warning.mayGoStale ?? []).length > 0
}

export function dismissUnusedBought() {
  set(null)
}

export function useUnusedBought(): UnusedBought | null {
  return useSyncExternalStore(
    (listener) => {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    () => shown
  )
}

/** "Kycklinggryta (tis 15 dec)", "A (…) och B (…)", "A, B och C". */
function joinSwedish(parts: string[]): string {
  if (parts.length <= 1) return parts.join('')
  return `${parts.slice(0, -1).join(', ')} och ${parts.at(-1)}`
}

/** "tis 15 dec" */
function day(date: string): string {
  return `${weekdayShort(date).toLowerCase()} ${formatDay(date)}`
}

/** The warning's lead text, naming the dinners that were dropped. */
export function unusedBoughtLead(
  warning: UnusedBought,
  recipeName: (recipeId: string) => string
): string {
  const dinners = warning.droppedDinners.map(
    (dinner) => `${recipeName(dinner.recipeId)} (${day(dinner.date)})`
  )
  if (dinners.length === 0) {
    return 'Efter ändringen behövs inte allt som redan är köpt:'
  }
  return dinners.length === 1
    ? `${dinners[0]} är inte längre planerad, men det som köptes till den behövs inte nu:`
    : `${joinSwedish(dinners)} är inte längre planerade, men det som köptes till dem behövs inte nu:`
}

/** "Kycklingfilé 500 g", amounts rounded up like on the shopping list. */
export function unusedBoughtItemText(item: UnusedBoughtItem): string {
  const amount = formatAmount(item.amount, item.unit)
  return amount ? `${item.name} ${amount}` : item.name
}

/** The lead text about fresh goods that may go stale, naming moved dinners. */
export function mayGoStaleLead(
  warning: UnusedBought,
  recipeName: (recipeId: string) => string
): string {
  const moved = warning.movedDinners ?? []
  if (moved.length === 0) {
    return 'Det här är redan köpt men behövs först senare, och kan hinna bli dåligt:'
  }
  if (moved.length === 1) {
    const [dinner] = moved
    return `${recipeName(dinner.recipeId)} flyttades från ${day(dinner.from)} till ${day(dinner.to)}. Färskvarorna till den är redan köpta och kan hinna bli dåliga:`
  }
  return `${joinSwedish(
    moved.map(
      (dinner) =>
        `${recipeName(dinner.recipeId)} (${day(dinner.from)} → ${day(dinner.to)})`
    )
  )} flyttades. Färskvarorna till dem är redan köpta och kan hinna bli dåliga:`
}
