// Planned days outside the plan view (#136): a month calendar of the
// confirmed plan's days and the ones added by hand, without starting a plan
// (listPlanDays, #135). A day added by hand is a `PlanDay` like any other.
// And the recipes that fit a day, for the picker (#64, #220): a plan's day
// (listSlotCandidates) or any day from today on (listDayCandidates). Adding,
// changing and removing dinners are plan edits (edits.ts). With
// VITE_MOCK_API=true the plan mock answers them (mock-api.ts).
import { queryOptions } from '@tanstack/react-query'
import * as sdk from '@/api/generated/sdk.gen'
import type {
  CandidateRule,
  PlanDay,
  SlotCandidate
} from '@/api/generated/types.gen'
import { cachedKeys } from '@/api/stale'

export type { CandidateRule, SlotCandidate }

export const plannedDaysQueryOptions = (from: string, to: string) =>
  queryOptions({
    queryKey: [
      ...cachedKeys.plannedDays,
      from,
      to
    ],
    /** The planned days from `from` to `to`, sorted: the confirmed plan's and the hand-added ones. */
    queryFn: async (): Promise<PlanDay[]> => {
      const { data } = await sdk.listPlanDays({
        query: {
          from,
          to
        },
        throwOnError: true
      })
      return data
    }
  })

/** How far ahead the start-plan drawer looks for hand-added dinners. */
export const HAND_ADDED_WINDOW_DAYS = 100

/**
 * Every main recipe for a day, fewest broken rules first: a day of the plan
 * `planId`, or with no plan any day from today on. Never sends `protein`: the
 * picker filters the list itself.
 */
export const candidatesQueryOptions = (
  planId: string | undefined,
  date: string
) =>
  queryOptions({
    queryKey: [
      ...cachedKeys.candidates,
      planId ?? 'days',
      date
    ],
    queryFn: async (): Promise<SlotCandidate[]> => {
      const { data } = planId
        ? await sdk.listSlotCandidates({
            path: {
              planId,
              date
            },
            throwOnError: true
          })
        : await sdk.listDayCandidates({
            path: {
              date
            },
            throwOnError: true
          })
      return data
    },
    // They depend on the days around, the conditions, the settings and the
    // recipes, and are only read when a day's menu or the picker opens, so
    // they're read again every time instead of using the app's 30 s default.
    staleTime: 0
  })
