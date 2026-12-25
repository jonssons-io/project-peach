// The warning about bought ingredients a change of the active plan leaves
// unused (#81, contract #80). Every request that changes the active plan's
// dinners or an event (swap, re-roll, placing or clearing a dinner, extra,
// side, confirming a draft into it, a hand-added day, clearing all, and adding,
// changing or removing an event) answers with `unusedBought`, null when
// nothing bought is left over. It's only in the answer to the change: GET
// never has it. The lists are rebuilt in the same transaction, so reading
// them right after the answer shows what the warning points at.
//
// Which requests those are is the contract's to say, so nothing in the app
// lists them: the app's QueryClient hands every mutation's answer to
// `afterChangeAnswer`, which acts on the field wherever it is (#310).
import type { QueryClient } from '@tanstack/react-query'
import { useSyncExternalStore } from 'react'
import type {
  UnusedBought,
  UnusedBoughtAnswer,
  UnusedBoughtItem
} from '@/api/generated/types.gen'
import { shoppingListsQueryOptions } from '@/features/shopping/api'
import { formatAmount } from '@/features/shopping/labels'
import { t } from '@/lib/i18n'
import { formatWeekdayAndDay } from './dates'

export type { UnusedBought, UnusedBoughtItem }

/** More dropped dinners than this are counted, not named (decided 19 Dec 2026). */
export const MAX_NAMED_DINNERS = 3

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
 * What every change that answers with `unusedBought` is followed by: the
 * warning it answered with is shown, and the shopping lists, which the change
 * rebuilt, are read again. An answer without the field is left alone, and so
 * is the edit of a draft: it has no lists, answers null and leaves the
 * warning as it is.
 */
export function afterChangeAnswer(
  queryClient: QueryClient,
  answer: unknown
): Promise<void> | undefined {
  if (
    typeof answer !== 'object' ||
    answer === null ||
    !('unusedBought' in answer)
  ) {
    return undefined
  }
  if ('status' in answer && answer.status === 'draft') return undefined
  reportUnusedBought(answer as UnusedBoughtAnswer)
  return queryClient.invalidateQueries({
    queryKey: shoppingListsQueryOptions().queryKey
  })
}

/**
 * Shows the warning a change answered with. A change of the active plan
 * without one (null, or no field) hides the last one, which may no longer be
 * true. Only for changes of the active plan: a draft edit leaves the warning
 * as it is.
 */
export function reportUnusedBought(answer: UnusedBoughtAnswer | undefined) {
  const warning = answer?.unusedBought ?? null
  set(warning && hasWarning(warning) ? warning : null)
}

/** Something to list: the contract never sends four empty arrays, but a warning with no goods says nothing. */
function hasWarning(warning: UnusedBought): boolean {
  return warning.items.length > 0 || warning.mayGoStale.length > 0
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
export function joinSwedish(parts: string[]): string {
  return new Intl.ListFormat('sv', {
    type: 'conjunction'
  }).format(parts)
}

/** The warning's lead text, naming the dinners that were dropped. */
export function unusedBoughtLead(
  warning: UnusedBought,
  recipeName: (recipeId: string) => string
): string {
  const dinners = warning.droppedDinners.map((dinner) =>
    t('plan.unusedBought.dinnerOnDay', {
      recipe: recipeName(dinner.recipeId),
      day: formatWeekdayAndDay(dinner.date)
    })
  )
  if (dinners.length === 0) {
    return t('plan.unusedBought.leadNoDinner')
  }
  if (dinners.length > MAX_NAMED_DINNERS) {
    return t('plan.unusedBought.leadManyDinners', {
      number: dinners.length
    })
  }
  return t('plan.unusedBought.lead', {
    count: dinners.length,
    dinners: joinSwedish(dinners)
  })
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
  const moved = warning.movedDinners
  if (moved.length === 0) {
    return t('plan.unusedBought.staleLeadNoDinner')
  }
  if (moved.length === 1) {
    const [dinner] = moved
    return t('plan.unusedBought.staleLeadOneDinner', {
      recipe: recipeName(dinner.recipeId),
      from: formatWeekdayAndDay(dinner.from),
      to: formatWeekdayAndDay(dinner.to)
    })
  }
  return t('plan.unusedBought.staleLeadManyDinners', {
    dinners: joinSwedish(
      moved.map((dinner) =>
        t('plan.unusedBought.dinnerMoved', {
          recipe: recipeName(dinner.recipeId),
          from: formatWeekdayAndDay(dinner.from),
          to: formatWeekdayAndDay(dinner.to)
        })
      )
    )
  })
}
