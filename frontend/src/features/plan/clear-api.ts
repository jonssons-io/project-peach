// Clearing all planned dinners (#139, backend #138): the generated
// `clearCurrentPlans` (POST /api/v1/plans/current/clear). The confirmed plan
// loses every day from today on (it is deleted if none is left before
// today), a draft is deleted, days before today and hand-added days outside
// the plan stay, and the removed days return their packs to the freezer and
// lose their calendar entries. Nothing to clear is not an error. The answer
// carries `unusedBought` (#80): the lists go with the plan, so everything
// bought for the cleared dinners is left over (see unused-bought.ts).
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { clearCurrentPlans } from '@/api/generated/sdk.gen'
import type { CurrentPlansWithUnusedBought } from '@/api/generated/types.gen'
import { freezerPacksQueryOptions } from '@/features/freezer/api'
import { freezerMealsQueryOptions } from '@/features/freezer/meals-api'
import { SHOPPING_QUEUE } from '@/features/shopping/api'
import { type CurrentPlans, type PlanPeriod, useRefreshPlans } from './api'
import { reportUnusedBought } from './unused-bought'

/** What clearing removes, for the confirmation: days counted from today. */
export type ClearScope = {
  /** The confirmed plan's days from today on, or null if it has none. */
  confirmed:
    | (PlanPeriod & {
        count: number
      })
    | null
  /** There is a draft, which is deleted too. */
  draft: PlanPeriod | null
}

export function clearScope(plans: CurrentPlans, todayDay: string): ClearScope {
  const days = (plans.active?.days ?? []).filter((day) => day.date >= todayDay)
  return {
    confirmed:
      days.length > 0
        ? {
            firstDay: days[0].date,
            lastDay: days[days.length - 1].date,
            count: days.length
          }
        : null,
    draft: plans.draft
      ? {
          firstDay: plans.draft.firstDay,
          lastDay: plans.draft.lastDay
        }
      : null
  }
}

export async function clearPlannedDinners(): Promise<CurrentPlansWithUnusedBought> {
  const { data } = await clearCurrentPlans({
    throwOnError: true
  })
  return data
}

/**
 * Clears every planned dinner from today on. The freed packs return to the
 * freezer and the shopping lists change, so those are re-read too.
 */
export function useClearPlannedDinners() {
  const refresh = useRefreshPlans()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: clearPlannedDinners,
    scope: SHOPPING_QUEUE,
    onSuccess: (answer) => {
      reportUnusedBought(answer)
      return Promise.all([
        refresh(),
        queryClient.invalidateQueries({
          queryKey: freezerPacksQueryOptions().queryKey
        }),
        queryClient.invalidateQueries({
          queryKey: freezerMealsQueryOptions().queryKey
        })
      ])
    }
  })
}
