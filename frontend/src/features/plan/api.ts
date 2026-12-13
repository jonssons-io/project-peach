// The plan calls and types come from the contract (#58, #62, #64, #66, #72,
// #84, #174): getCurrentPlans, createPlan, confirmPlan, deletePlan,
// swapPlanDays, rerollPlanDay, clearPlanDayDinner and setPlanDaySide in the
// generated client. The household has one confirmed plan. A draft can be
// started at any time, and confirming it merges it into the confirmed plan:
// the draft's days (from today on) replace the confirmed days in its period,
// the confirmed days after it are kept or removed as the draft's
// `keepLaterDinners` says, and a gap between them joins the plan as days
// without dinner. Replaced and removed days stop claiming their freezer packs
// (packs are claimed when a plan is read; nothing is returned, #20 deducts
// later) and lose their calendar entries. A merged plan has no length limit.
// Starting a plan replaces the household's draft, if it has one, and is
// refused with 422 for an invalid period: the first day before today, the
// last day before the first, or more than 42 days.
//
// Still hand-written, because the contract doesn't have them yet:
//   - `PlanDinner.extra` and PUT …/days/{date}/extra (#70): in the contract
//     since #250, switched over by the leftover days frontend
//   - `unusedBought` on the answer to a change (#80, #81), see
//     unused-bought.ts
import {
  queryOptions,
  useMutation,
  useQueryClient
} from '@tanstack/react-query'
import { client } from '@/api/generated/client.gen'
import {
  clearPlanDayDinner,
  confirmPlan as confirmPlanRequest,
  createPlan,
  deletePlan,
  getCurrentPlans as getCurrentPlansRequest,
  getPlanLengthSuggestion,
  rerollPlanDay as rerollPlanDayRequest,
  setPlanDaySide as setPlanDaySideRequest,
  swapPlanDays as swapPlanDaysRequest
} from '@/api/generated/sdk.gen'
import type {
  Plan as ContractPlan,
  PlanDay as ContractPlanDay,
  PlanDinner as ContractPlanDinner,
  FreezerCoverage,
  FreezerPortion,
  NoSuitableOption,
  PlanDaySideInput,
  PlanInput,
  PlanLengthSuggestion,
  PlannedPack,
  PlanStatus,
  PlanSwap,
  SlotRule
} from '@/api/generated/types.gen'
import { freezerPacksQueryOptions } from '@/features/freezer/api'
import { freezerMealsQueryOptions } from '@/features/freezer/meals-api'
import {
  SHOPPING_QUEUE,
  shoppingListsQueryOptions
} from '@/features/shopping/api'
import { reportUnusedBought, type WithUnusedBought } from './unused-bought'

export type {
  FreezerCoverage,
  FreezerPortion,
  NoSuitableOption,
  PlanInput,
  PlanLengthSuggestion,
  PlannedPack,
  PlanStatus,
  PlanSwap,
  SlotRule
}

/** The longest period one plan is started for, in days. */
export const MAX_PLAN_DAYS = 42

/** Where a dinner's extra servings go (#71). */
export type LeftoversUse = 'day' | 'freezer' | 'none'

export type PlanExtra = {
  /**
   * `day`: the days with `leftoversOf` set to this day eat them; `freezer`:
   * frozen as ready-made meals once cooked (stash deduction, #20); `none`:
   * cooked at the day's own servings.
   */
  use: LeftoversUse
  /** The extra servings cooked; 0 for `none`. */
  servings: number
}

/** A cooking day's new choice for its extra servings (#71). */
export type PlanDayExtra =
  | {
      use: 'day'
      /** A day within FRIDGE_DAYS after it, which eats the leftovers. */
      date: string
    }
  | {
      use: 'freezer' | 'none'
    }

/**
 * The dinner planned for a day: the contract's, with the day's extra
 * servings (#71).
 * TODO(#70): the contract has `extra` now (leftover days, #250), with a
 * `date` on `PlanExtra`, but the plan screen and its mock still use this
 * hand-written shape, which the generated one is assignable to. Optional
 * here, and the UI reads a missing one as null. What it holds: on a cooking day whose recipe is leftover friendly (or whose
 * oversized pack gives extra servings, #19), what happens to the extra
 * servings; null on any other day. `servings` already includes the extra.
 */
export type PlanDinner = Omit<ContractPlanDinner, 'extra'> & {
  extra?: PlanExtra | null
}

export type PlanDay = Omit<ContractPlanDay, 'dinner'> & {
  /** `null` when the day has no dinner: see the contract's `PlanDay`. */
  dinner: PlanDinner | null
}

/**
 * A draft is the app's proposal, which we adjust and then confirm. A
 * confirmed plan is active; there is only one, and confirming a draft
 * merges it in (#85). `keepLaterDinners` is the draft's, and null on an
 * active plan.
 */
export type Plan = Omit<ContractPlan, 'days'> & {
  /** Every day of the period, in order. */
  days: PlanDay[]
}

export type PlanPeriod = Pick<Plan, 'firstDay' | 'lastDay'>

/** Starting a plan: its period, and what to do with later dinners. */
export type StartPlanBody = Required<PlanInput>

/** A day's new side: one of its recipe's preferred sides, or none (#73). */
export type PlanDaySide = PlanDaySideInput

/**
 * The household's plans that still matter: the active plan until its last
 * day has passed, and the draft being worked on.
 */
export type CurrentPlans = {
  active: Plan | null
  draft: Plan | null
}

const bearer = [
  {
    scheme: 'bearer',
    type: 'http'
  }
] as const

export async function getCurrentPlans(): Promise<CurrentPlans> {
  const { data } = await getCurrentPlansRequest({
    throwOnError: true
  })
  return data
}

export async function startPlan(body: StartPlanBody): Promise<Plan> {
  const { data } = await createPlan({
    body,
    throwOnError: true
  })
  return data
}

/**
 * Confirms a draft. With a confirmed plan it merges into it, and the answer
 * is the merged plan, with the confirmed plan's id.
 */
export async function confirmPlan(
  planId: string
): Promise<WithUnusedBought<Plan>> {
  const { data } = await confirmPlanRequest({
    path: {
      planId
    },
    throwOnError: true
  })
  return data
}

export async function discardPlan(planId: string): Promise<void> {
  await deletePlan({
    path: {
      planId
    },
    throwOnError: true
  })
}

export async function swapPlanDays(
  planId: string,
  body: PlanSwap
): Promise<WithUnusedBought<Plan>> {
  const { data } = await swapPlanDaysRequest({
    path: {
      planId
    },
    body,
    throwOnError: true
  })
  return data
}

export async function rerollPlanDay(
  planId: string,
  date: string
): Promise<WithUnusedBought<Plan>> {
  const { data } = await rerollPlanDayRequest({
    path: {
      planId,
      date
    },
    throwOnError: true
  })
  return data
}

/**
 * Takes a day's dinner away, leaving it empty ("Inget förslag") until a
 * recipe is picked or Nytt förslag proposes one. Refused (422) for a day
 * before today and for a no-dinner or Rester day, which its condition
 * decides. Leftovers days of its dinner get a proposal of their own.
 */
export async function clearPlanDinner(
  planId: string,
  date: string
): Promise<WithUnusedBought<Plan>> {
  const { data } = await clearPlanDayDinner({
    path: {
      planId,
      date
    },
    throwOnError: true
  })
  return data
}

/**
 * TODO(#70): the contract has `setPlanDayExtra` now, but the plan screen
 * still uses the hand-written body, so this is a hand-written request.
 */
export async function setPlanDayExtra(
  planId: string,
  date: string,
  body: PlanDayExtra
): Promise<WithUnusedBought<Plan>> {
  const { data } = await client.put<
    {
      200: WithUnusedBought<Plan>
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/plans/{planId}/days/{date}/extra',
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

export async function setPlanDaySide(
  planId: string,
  date: string,
  body: PlanDaySide
): Promise<WithUnusedBought<Plan>> {
  const { data } = await setPlanDaySideRequest({
    path: {
      planId,
      date
    },
    body,
    throwOnError: true
  })
  return data
}

export const currentPlansQueryOptions = () =>
  queryOptions({
    queryKey: [
      'plans',
      'current'
    ],
    queryFn: getCurrentPlans
  })

/**
 * How many dinners the freezer covers, and a plan length from it (#74). The
 * freezer changes often, so it's asked for again every time the start-plan
 * drawer opens and never kept. It isn't retried: the suggestion is advice,
 * and the drawer works without it.
 */
export const planLengthSuggestionQueryOptions = () =>
  queryOptions({
    queryKey: [
      'plans',
      'length-suggestion'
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

/**
 * Re-reads the plans, and the shopping lists made from the active plan: a
 * plan that's started, confirmed or discarded can change them.
 */
export function useRefreshPlans() {
  const queryClient = useQueryClient()
  return () =>
    Promise.all([
      queryClient.invalidateQueries({
        queryKey: currentPlansQueryOptions().queryKey
      }),
      queryClient.invalidateQueries({
        queryKey: shoppingListsQueryOptions().queryKey
      }),
      // A dinner's extra servings may add or drop a box to freeze (#71).
      queryClient.invalidateQueries({
        queryKey: freezerMealsQueryOptions().queryKey
      })
    ])
}

/**
 * Asks the app for a proposal for the period, replacing any draft. A draft
 * that removes the confirmed plan's later days makes them stop claiming
 * freezer packs at once, so the packs are re-read too.
 */
export function useStartPlan() {
  const refresh = useRefreshPlans()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: startPlan,
    onSuccess: () =>
      Promise.all([
        refresh(),
        queryClient.invalidateQueries({
          queryKey: freezerPacksQueryOptions().queryKey
        })
      ])
  })
}

/**
 * Puts an edited plan in the cache at once, then re-reads as above. An edit
 * of the confirmed plan may leave bought ingredients unused, which shows a
 * warning (#81).
 */
export function useEditedPlan() {
  const queryClient = useQueryClient()
  const refresh = useRefreshPlans()
  return (plan: WithUnusedBought<Plan>) => {
    if (plan.status === 'active') reportUnusedBought(plan)
    queryClient.setQueryData<CurrentPlans>(
      currentPlansQueryOptions().queryKey,
      (current) =>
        current && {
          ...current,
          [plan.status]: plan
        }
    )
    return refresh()
  }
}

/** Swaps two days' dinners, or moves a dinner to an empty day (#67). */
export function useSwapPlanDays() {
  const edited = useEditedPlan()
  return useMutation({
    mutationFn: ({
      plan,
      ...body
    }: PlanSwap & {
      plan: Plan
    }) => swapPlanDays(plan.id, body),
    scope: SHOPPING_QUEUE,
    onSuccess: edited
  })
}

/** Replaces a day's dinner with another recipe that passes its rules (#67). */
export function useRerollPlanDay() {
  const edited = useEditedPlan()
  return useMutation({
    mutationFn: ({ plan, date }: { plan: Plan; date: string }) =>
      rerollPlanDay(plan.id, date),
    scope: SHOPPING_QUEUE,
    onSuccess: edited
  })
}

/** Leaves a day without dinner until one is picked or proposed. */
export function useClearPlanDinner() {
  const edited = useEditedPlan()
  return useMutation({
    mutationFn: ({ plan, date }: { plan: Plan; date: string }) =>
      clearPlanDinner(plan.id, date),
    scope: SHOPPING_QUEUE,
    onSuccess: edited
  })
}

/** Picks where a day's extra servings go (#71). */
export function useSetPlanDayExtra() {
  const edited = useEditedPlan()
  return useMutation({
    mutationFn: ({
      plan,
      date,
      extra
    }: {
      plan: Plan
      date: string
      extra: PlanDayExtra
    }) => setPlanDayExtra(plan.id, date, extra),
    scope: SHOPPING_QUEUE,
    onSuccess: edited
  })
}

/** Changes or removes a day's side (#73). */
export function useSetPlanDaySide() {
  const edited = useEditedPlan()
  return useMutation({
    mutationFn: ({
      plan,
      date,
      side
    }: PlanDaySide & {
      plan: Plan
      date: string
    }) =>
      setPlanDaySide(plan.id, date, {
        side
      }),
    scope: SHOPPING_QUEUE,
    onSuccess: edited
  })
}

/**
 * Confirms a draft. A draft that overlaps the confirmed plan replaces or
 * removes its days, which then stop claiming their freezer packs (#85), so
 * the freezer is re-read too.
 */
export function useConfirmPlan() {
  const refresh = useRefreshPlans()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (plan: Plan) => confirmPlan(plan.id),
    scope: SHOPPING_QUEUE,
    onSuccess: (merged) => {
      // Merging may drop confirmed dinners that were already shopped for.
      reportUnusedBought(merged)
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

export function useDiscardPlan() {
  const refresh = useRefreshPlans()
  return useMutation({
    mutationFn: (plan: Plan) => discardPlan(plan.id),
    onSuccess: refresh
  })
}
