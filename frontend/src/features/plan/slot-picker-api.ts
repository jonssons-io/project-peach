// The empty-slot picker's calls, from the contract (#64, #220):
//   GET /api/v1/plans/{planId}/days/{date}/candidates  -> SlotCandidate[]
//   PUT /api/v1/plans/{planId}/days/{date}/dinner      -> Plan
// The frontend never sends `protein`: it filters the list itself.
import { queryOptions, useMutation } from '@tanstack/react-query'
import { listSlotCandidates, setPlanDayDinner } from '@/api/generated/sdk.gen'
import type {
  CandidateRule,
  SlotCandidate as ContractSlotCandidate
} from '@/api/generated/types.gen'
import { SHOPPING_QUEUE } from '@/features/shopping/api'
import {
  type FreezerCoverage,
  type Plan,
  type PlannedPack,
  useEditedPlan
} from './api'
import type { WithUnusedBought } from './unused-bought'

export type { CandidateRule }

/**
 * A main recipe that could fill a day, and the rules it would break. The
 * contract gives `recipeId` and `brokenRules` only.
 * TODO(#68): freezer-aware planning adds `coverage` and `packs`; until then
 * they're absent from the live API, so they're optional here and the picker
 * reads them as "no coverage, no packs".
 */
export type SlotCandidate = ContractSlotCandidate & {
  /** How well the freezer's unclaimed stock covers the recipe (#68). */
  coverage?: FreezerCoverage
  /** The unclaimed packs the recipe would use on the day (#68). */
  packs?: PlannedPack[]
}

/**
 * Every main recipe for the day, fewest broken rules first. Never sends
 * `protein`.
 */
export async function getSlotCandidates(
  planId: string,
  date: string
): Promise<SlotCandidate[]> {
  const { data } = await listSlotCandidates({
    path: {
      planId,
      date
    },
    throwOnError: true
  })
  return data
}

/**
 * Puts a main recipe on a day of the draft or active plan, at the day's
 * servings, replacing what the day had. Refused (422) for a day before
 * today, a no-dinner or leftovers day, and a side or unknown recipe. The
 * answer has no `unusedBought` until #80.
 */
export async function placeDinner(
  planId: string,
  date: string,
  recipeId: string
): Promise<WithUnusedBought<Plan>> {
  const { data } = await setPlanDayDinner({
    path: {
      planId,
      date
    },
    body: {
      recipeId
    },
    throwOnError: true
  })
  return data as unknown as WithUnusedBought<Plan>
}

export const slotCandidatesQueryOptions = (planId: string, date: string) =>
  queryOptions({
    queryKey: [
      'plans',
      planId,
      'days',
      date,
      'candidates'
    ],
    queryFn: () => getSlotCandidates(planId, date),
    // They depend on the whole plan, the conditions, the settings and the
    // recipes, and are only read when a day's menu or the picker opens, so
    // they're read again every time instead of using the app's 30 s default.
    staleTime: 0
  })

/**
 * Places a recipe on a day, then re-reads the plans and shopping lists. On
 * the confirmed plan it may leave bought ingredients unused (#81).
 */
export function usePlaceDinner() {
  const edited = useEditedPlan()
  return useMutation({
    mutationFn: ({
      plan,
      date,
      recipeId
    }: {
      plan: Plan
      date: string
      recipeId: string
    }) => placeDinner(plan.id, date, recipeId),
    scope: SHOPPING_QUEUE,
    onSuccess: edited
  })
}
