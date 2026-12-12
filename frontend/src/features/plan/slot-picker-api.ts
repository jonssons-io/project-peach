// PROVISIONAL (#65): the empty-slot picker's endpoints aren't in
// backend/openapi/peach.yaml yet (#64 publishes them). These hand-written
// types and calls follow the plan endpoints' conventions (see api.ts) and
// are answered by the plan mock (mock-api.ts) when VITE_MOCK_API=true.
// TODO(#64): once the contract is merged, regenerate the client and replace
// these types and request functions with the generated ones. The assumed
// contract is posted on #64.
//
//   GET /api/v1/plans/{planId}/days/{date}/candidates[?protein=<id>|none|unclaimed]
//       -> SlotCandidate[]
// PROVISIONAL (#69): each candidate has its freezer coverage and the packs
// it would use, from the stock the plan's other days haven't claimed, and
// candidates breaking equally few rules list better coverage first.
//   PUT /api/v1/plans/{planId}/days/{date}/dinner   PlaceDinner -> Plan
import { queryOptions, useMutation } from '@tanstack/react-query'
import { client } from '@/api/generated/client.gen'
import { SHOPPING_QUEUE } from '@/features/shopping/api'
import {
  type FreezerCoverage,
  type Plan,
  type PlannedPack,
  type SlotRule,
  useEditedPlan
} from './api'
import type { WithUnusedBought } from './unused-bought'

/**
 * A rule a recipe would break on a day. The slot-emptying rules (#16), but
 * per recipe: a gap names the recipe's own protein or family. The special
 * rule is split in two, since a recipe can break it either way.
 */
export type CandidateRule =
  | Exclude<
      SlotRule,
      {
        rule: 'special'
      }
    >
  | {
      /** The day is special, and the recipe doesn't have its tag. */
      rule: 'missingTag'
      tag: string
    }
  | {
      /** The day is ordinary, and the recipe has special tags. */
      rule: 'specialRecipe'
      tags: string[]
    }

/** A main recipe that could fill a day, and the rules it would break. */
export type SlotCandidate = {
  recipeId: string
  /** In the order of `CandidateRule`; empty when the recipe passes. */
  brokenRules: CandidateRule[]
  /**
   * How well the freezer's unclaimed stock covers the recipe at the day's
   * servings (#69).
   */
  coverage: FreezerCoverage
  /** The unclaimed packs the recipe would use on the day (#69). */
  packs: PlannedPack[]
}

/** The body of placing a recipe on a day. */
export type PlaceDinner = {
  recipeId: string
}

const bearer = [
  {
    scheme: 'bearer',
    type: 'http'
  }
] as const

/**
 * Every main recipe for the day, fewest broken rules first, then the best
 * freezer coverage (#69), then by name. `protein` keeps only recipes with
 * that main protein ingredient, `none` for recipes without one, or
 * `unclaimed` for recipes whose main protein has an unclaimed pack (#69).
 */
export async function getSlotCandidates(
  planId: string,
  date: string,
  protein?: string
): Promise<SlotCandidate[]> {
  const { data } = await client.get<
    {
      200: SlotCandidate[]
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/plans/{planId}/days/{date}/candidates',
    path: {
      planId,
      date
    },
    query: protein
      ? {
          protein
        }
      : undefined,
    throwOnError: true
  })
  return data
}

/**
 * Puts a main recipe on a day of the draft or active plan, at the day's
 * servings, replacing what the day had. Refused (422) for a day before
 * today, a no-dinner or leftovers day, and a side or unknown recipe.
 */
export async function placeDinner(
  planId: string,
  date: string,
  body: PlaceDinner
): Promise<WithUnusedBought<Plan>> {
  const { data } = await client.put<
    {
      200: WithUnusedBought<Plan>
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/plans/{planId}/days/{date}/dinner',
    path: {
      planId,
      date
    },
    body,
    headers: {
      'Content-Type': 'application/json'
    },
    throwOnError: true
  })
  return data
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
    }) =>
      placeDinner(plan.id, date, {
        recipeId
      }),
    scope: SHOPPING_QUEUE,
    onSuccess: edited
  })
}
