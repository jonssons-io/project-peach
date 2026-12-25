// The plans and their types come from the contract (#58, #62, #64, #66, #72,
// #84, #174). The household has one confirmed plan. A draft can be
// started at any time, and confirming it merges it into the confirmed plan:
// the draft's days (from today on) replace the confirmed days in its period,
// the confirmed days after it are kept or removed as the draft's
// `keepLaterDinners` says, and a gap between them joins the plan as days
// without dinner. Replaced and removed days stop claiming their freezer packs
// (an active plan's days hold their packs, #20) and lose their calendar entries. A merged plan has no length limit.
// Starting a plan replaces the household's draft, if it has one, and is
// refused with 422 for an invalid period: the first day before today, the
// last day before the first, or more than 42 days.
//
// Leftover days (#70, #254): a dinner's `extra` says where its extra servings
// go, and `setPlanDayExtra` changes it.
//
// Every edit answers with `unusedBought` (#80), see unused-bought.ts. The
// edits themselves are in edits.ts.
import { queryOptions } from '@tanstack/react-query'
import {
  getCurrentPlans as getCurrentPlansRequest,
  getPlanLengthSuggestion
} from '@/api/generated/sdk.gen'
import type {
  FreezerCoverage,
  FreezerPortion,
  NoSuitableOption,
  Plan,
  PlanDay,
  PlanDayExtraInput,
  PlanDaySidesInput,
  PlanDinner,
  PlanExtra,
  PlanInput,
  PlanLengthSuggestion,
  PlannedPack,
  PlanStatus,
  PlanSwap,
  PlanWithUnusedBought,
  SlotRule
} from '@/api/generated/types.gen'
import { cachedKeys } from '@/api/stale'
import { STASH_REFETCH_MS } from '@/features/freezer/api'

export type {
  FreezerCoverage,
  FreezerPortion,
  NoSuitableOption,
  Plan,
  PlanDay,
  PlanDinner,
  PlanExtra,
  PlanInput,
  PlanLengthSuggestion,
  PlannedPack,
  PlanStatus,
  PlanSwap,
  PlanWithUnusedBought,
  SlotRule
}

/** The longest period one plan is started for, in days. */
export const MAX_PLAN_DAYS = 42

/** Where a dinner's extra servings go (#71). */
export type LeftoversUse = PlanExtra['use']

/** A cooking day's new choice for its extra servings (#71). */
export type PlanDayExtra = PlanDayExtraInput

export type PlanPeriod = Pick<Plan, 'firstDay' | 'lastDay'>

/** Starting a plan: its period, and what to do with later dinners. */
export type StartPlanBody = Required<Omit<PlanInput, 'keepHandAddedDinners'>> &
  Pick<PlanInput, 'keepHandAddedDinners'>

/**
 * Whether a draft was started to keep the hand-added dinners in its period
 * (the draft echoes the choice; true when it doesn't say).
 */
export function keepsHandAdded(plan: Plan): boolean {
  return plan.keepHandAddedDinners ?? true
}

/** All of a day's sides, from its recipe's preferred ones (#73, #338). */
export type PlanDaySides = PlanDaySidesInput

/**
 * The household's plans that still matter: the active plan until its last
 * day has passed, and the draft being worked on.
 */
export type CurrentPlans = {
  active: Plan | null
  draft: Plan | null
}

export async function getCurrentPlans(): Promise<CurrentPlans> {
  const { data } = await getCurrentPlansRequest({
    throwOnError: true
  })
  return data
}

export const currentPlansQueryOptions = () =>
  queryOptions({
    queryKey: cachedKeys.plans,
    queryFn: getCurrentPlans,
    // The background pass makes deductions real and changes the days' packs
    // without a request from us (#277).
    refetchInterval: STASH_REFETCH_MS
  })

/**
 * How many dinners the freezer covers, and a plan length from it (#74). The
 * freezer changes often, so it's asked for again every time the start-plan
 * drawer opens and never kept. It isn't retried: the suggestion is advice,
 * and the drawer works without it.
 */
export const planLengthSuggestionQueryOptions = () =>
  queryOptions({
    // Never kept, so no change marks it stale (src/api/stale.ts).
    queryKey: [
      'plan-length-suggestion'
    ],
    queryFn: async () => {
      const { data } = await getPlanLengthSuggestion({
        throwOnError: true
      })
      return data
    },
    staleTime: 0,
    gcTime: 0,
    retry: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false
  })

/** What clearing removes, for the confirmation: days counted from today (#139). */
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

/**
 * Clearing all planned dinners (#139, backend #138): the confirmed plan loses
 * every day from today on (it is deleted if none is left before today), a
 * draft is deleted, and days before today and hand-added days outside the
 * plan stay.
 */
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
