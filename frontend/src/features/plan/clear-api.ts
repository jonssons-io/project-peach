// PROVISIONAL (#139): clearing all planned dinners, until #138 publishes it.
// The call, its types and the hook live here; the mock is clear-mock-api.ts.
// TODO(#138): once the contract is merged, regenerate the client and replace
// clearPlannedDinners with the generated call. The assumed contract is the
// comment "Assumed contract for #139" on #138:
//   POST /api/v1/plans/current/clear   (no body) -> 200 CurrentPlans
// The confirmed plan loses every day from today on (it is deleted if none is
// left before today), and a draft is deleted. Days before today stay. The
// removed days return their packs to the freezer and lose their calendar
// entries. Nothing to clear is not an error: 200 with the same body.
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { client } from '@/api/generated/client.gen'
import { freezerPacksQueryOptions } from '@/features/freezer/api'
import { freezerMealsQueryOptions } from '@/features/freezer/meals-api'
import { SHOPPING_QUEUE } from '@/features/shopping/api'
import { type CurrentPlans, type PlanPeriod, useRefreshPlans } from './api'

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

export async function clearPlannedDinners(): Promise<CurrentPlans> {
  const { data } = await client.post<
    {
      200: CurrentPlans
    },
    unknown,
    true
  >({
    security: [
      {
        scheme: 'bearer',
        type: 'http'
      }
    ],
    url: '/api/v1/plans/current/clear',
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
    onSuccess: () =>
      Promise.all([
        refresh(),
        queryClient.invalidateQueries({
          queryKey: freezerPacksQueryOptions().queryKey
        }),
        queryClient.invalidateQueries({
          queryKey: freezerMealsQueryOptions().queryKey
        })
      ])
  })
}
