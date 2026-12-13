// Planned days outside the plan view (#136): a month calendar, and a dinner
// added to, changed on or removed from any day from today on, without
// starting a plan.
//
// PROVISIONAL (#135): the endpoints are the assumed contract posted on #135
// (`Ask:` comment). The calendar uses the generated `PlanDay` and
// `SlotCandidate`; only the four calls are hand-written. A dinner added by
// hand is a `PlanDay` like any other, whoever stores it.
//   GET    /api/v1/plans/days?from&to             -> PlanDay[]
//   GET    /api/v1/plans/days/{date}/candidates   -> SlotCandidate[]
//   PUT    /api/v1/plans/days/{date}/dinner       -> PlanDay
//   DELETE /api/v1/plans/days/{date}/dinner       -> 204
// 422 for a range over 100 days or a day before today. They serve days inside
// the confirmed plan the same way. With VITE_MOCK_API=true the plan mock
// answers them (mock-api.ts).
// TODO(#135): replace these with the generated calls once the contract is
// merged and the client regenerated.
import {
  queryOptions,
  useMutation,
  useQueryClient
} from '@tanstack/react-query'
import { client } from '@/api/generated/client.gen'
import type { PlanDay, SlotCandidate } from '@/api/generated/types.gen'
import { freezerPacksQueryOptions } from '@/features/freezer/api'
import { freezerMealsQueryOptions } from '@/features/freezer/meals-api'
import {
  SHOPPING_QUEUE,
  shoppingListsQueryOptions
} from '@/features/shopping/api'

const security = [
  {
    scheme: 'bearer',
    type: 'http'
  }
] as const

/** The planned days from `from` to `to`, sorted, whoever planned them. */
export async function listPlannedDays(
  from: string,
  to: string
): Promise<PlanDay[]> {
  const { data } = await client.get({
    security: [
      ...security
    ],
    url: '/api/v1/plans/days',
    query: {
      from,
      to
    },
    throwOnError: true
  })
  return data as PlanDay[]
}

/** Every main recipe for a day outside any plan, fewest broken rules first. */
export async function listDayCandidates(
  date: string
): Promise<SlotCandidate[]> {
  const { data } = await client.get({
    security: [
      ...security
    ],
    url: '/api/v1/plans/days/{date}/candidates',
    path: {
      date
    },
    throwOnError: true
  })
  return data as SlotCandidate[]
}

/** Puts a main recipe on a day from today on, replacing what it had. */
export async function putDayDinner(
  date: string,
  recipeId: string
): Promise<PlanDay> {
  const { data } = await client.put({
    security: [
      ...security
    ],
    url: '/api/v1/plans/days/{date}/dinner',
    path: {
      date
    },
    body: {
      recipeId
    },
    headers: {
      'Content-Type': 'application/json'
    },
    throwOnError: true
  })
  return data as PlanDay
}

/** Removes a day's dinner. A day added by hand is gone afterwards. */
export async function deleteDayDinner(date: string): Promise<void> {
  await client.delete({
    security: [
      ...security
    ],
    url: '/api/v1/plans/days/{date}/dinner',
    path: {
      date
    },
    throwOnError: true
  })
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
 * After a change to a day: the calendar, the plan view, the shopping lists
 * and the freezer packs and boxes are read again.
 */
function useRefreshAfterDayChange() {
  const queryClient = useQueryClient()
  return () =>
    Promise.all([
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
