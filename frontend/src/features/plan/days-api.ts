// Planned days outside the plan view (#136): a month calendar, and a dinner
// added to, changed on or removed from any day from today on, without
// starting a plan. The endpoints are #135's (listPlanDays, listDayCandidates,
// setDayDinner, clearDayDinner); a day added by hand is a `PlanDay` like any
// other. With VITE_MOCK_API=true the plan mock answers them (mock-api.ts).
// Changing or removing a dinner answers with `unusedBought` (#80): a day of
// the active plan, or a hand-added day already shopped for, may leave bought
// goods unused (see unused-bought.ts).
import {
  queryOptions,
  useMutation,
  useQueryClient
} from '@tanstack/react-query'
import {
  clearDayDinner,
  listDayCandidates as listDayCandidatesRequest,
  listPlanDays,
  setDayDinner
} from '@/api/generated/sdk.gen'
import type {
  PlanDay,
  PlanDayWithUnusedBought,
  SlotCandidate,
  UnusedBoughtAnswer
} from '@/api/generated/types.gen'
import { freezerPacksQueryOptions } from '@/features/freezer/api'
import { freezerMealsQueryOptions } from '@/features/freezer/meals-api'
import {
  SHOPPING_QUEUE,
  shoppingListsQueryOptions
} from '@/features/shopping/api'
import { reportUnusedBought } from './unused-bought'

/** The planned days from `from` to `to`, sorted: the confirmed plan's and the hand-added ones. */
export async function listPlannedDays(
  from: string,
  to: string
): Promise<PlanDay[]> {
  const { data } = await listPlanDays({
    query: {
      from,
      to
    },
    throwOnError: true
  })
  return data
}

/** Every main recipe for a day, fewest broken rules first. */
export async function listDayCandidates(
  date: string
): Promise<SlotCandidate[]> {
  const { data } = await listDayCandidatesRequest({
    path: {
      date
    },
    throwOnError: true
  })
  return data
}

/** Puts a main recipe on a day from today on, replacing what it had. */
export async function putDayDinner(
  date: string,
  recipeId: string
): Promise<PlanDayWithUnusedBought> {
  const { data } = await setDayDinner({
    path: {
      date
    },
    body: {
      recipeId
    },
    throwOnError: true
  })
  return data
}

/** Removes a day's dinner. A day added by hand is gone afterwards. */
export async function deleteDayDinner(
  date: string
): Promise<UnusedBoughtAnswer> {
  const { data } = await clearDayDinner({
    path: {
      date
    },
    throwOnError: true
  })
  return data
}

export const plannedDaysQueryOptions = (from: string, to: string) =>
  queryOptions({
    queryKey: [
      'plans',
      'days',
      from,
      to
    ],
    queryFn: () => listPlannedDays(from, to)
  })

/** How far ahead the start-plan drawer looks for hand-added dinners. */
export const HAND_ADDED_WINDOW_DAYS = 100

export const dayCandidatesQueryOptions = (date: string) =>
  queryOptions({
    queryKey: [
      'plans',
      'day-candidates',
      date
    ],
    queryFn: () => listDayCandidates(date),
    // They depend on the planned days around, the settings and the recipes,
    // so they're read again every time the picker opens.
    staleTime: 0
  })

/**
 * After a change to a day: the warning about bought goods it left unused is
 * shown, and the calendar, the plan view, the shopping lists and the freezer
 * packs and boxes are read again.
 */
function useRefreshAfterDayChange() {
  const queryClient = useQueryClient()
  return (answer: UnusedBoughtAnswer) => {
    reportUnusedBought(answer)
    return Promise.all([
      queryClient.invalidateQueries({
        queryKey: [
          'plans'
        ]
      }),
      queryClient.invalidateQueries({
        queryKey: shoppingListsQueryOptions().queryKey
      }),
      queryClient.invalidateQueries({
        queryKey: freezerPacksQueryOptions().queryKey
      }),
      queryClient.invalidateQueries({
        queryKey: freezerMealsQueryOptions().queryKey
      })
    ])
  }
}

/** Adds or changes the dinner on a day. */
export function usePlaceDayDinner() {
  const refresh = useRefreshAfterDayChange()
  return useMutation({
    mutationFn: ({ date, recipeId }: { date: string; recipeId: string }) =>
      putDayDinner(date, recipeId),
    scope: SHOPPING_QUEUE,
    onSuccess: refresh
  })
}

/** Removes the dinner from a day. */
export function useRemoveDayDinner() {
  const refresh = useRefreshAfterDayChange()
  return useMutation({
    mutationFn: ({ date }: { date: string }) => deleteDayDinner(date),
    scope: SHOPPING_QUEUE,
    onSuccess: refresh
  })
}
