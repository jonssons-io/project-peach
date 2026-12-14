// The plan calls and types come from the contract (#58, #62, #64, #66, #72,
// #84, #174): getCurrentPlans, createPlan, confirmPlan, deletePlan,
// swapPlanDays, rerollPlanDay, clearPlanDayDinner and setPlanDaySide in the
// generated client. The household has one confirmed plan. A draft can be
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
// Still hand-written, because the contract doesn't have it yet:
//   - `unusedBought` on the answer to a change (#80, #81), see
//     unused-bought.ts
import {
  type QueryClient,
  queryOptions,
  useMutation,
  useQueryClient
} from '@tanstack/react-query'
import {
  clearPlanDayDinner,
  confirmPlan as confirmPlanRequest,
  createPlan,
  deletePlan,
  getCurrentPlans as getCurrentPlansRequest,
  getPlanLengthSuggestion,
  rerollPlanDay as rerollPlanDayRequest,
  setPlanDayExtra as setPlanDayExtraRequest,
  setPlanDaySide as setPlanDaySideRequest,
  swapPlanDays as swapPlanDaysRequest
} from '@/api/generated/sdk.gen'
import type {
  FreezerCoverage,
  FreezerPortion,
  NoSuitableOption,
  Plan,
  PlanDay,
  PlanDayExtraInput,
  PlanDaySideInput,
  PlanDinner,
  PlanExtra,
  PlanInput,
  PlanLengthSuggestion,
  PlannedPack,
  PlanStatus,
  PlanSwap,
  SlotRule
} from '@/api/generated/types.gen'
import {
  freezerPacksQueryOptions,
  STASH_REFETCH_MS
} from '@/features/freezer/api'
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
  Plan,
  PlanDay,
  PlanDinner,
  PlanExtra,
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
 * Picks where a cooking day's extra servings go. Refused with 422 for a day
 * that has none to place or can't eat them, and with 409
 * `plannedMealReserved` while a later day has reserved the box the dinner
 * freezes.
 */
export async function setPlanDayExtra(
  planId: string,
  date: string,
  body: PlanDayExtra
): Promise<WithUnusedBought<Plan>> {
  const { data } = await setPlanDayExtraRequest({
    path: {
      planId,
      date
    },
    body,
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
      // The calendar's months (#136).
      queryClient.invalidateQueries({
        queryKey: [
          'plans',
          'days'
        ]
      }),
      queryClient.invalidateQueries({
        queryKey: shoppingListsQueryOptions().queryKey
      }),
      // A dinner's extra servings may add or drop a box to freeze (#71).
      queryClient.invalidateQueries({
        queryKey: freezerMealsQueryOptions().queryKey
      }),
      // A day of the active plan holds its packs and boxes out of the
      // freezer lists, so any change to a plan's days changes them (#277).
      queryClient.invalidateQueries({
        queryKey: freezerPacksQueryOptions().queryKey
      })
    ])
}

/**
 * Re-reads the plan, the packs and the boxes after the offline queue has
 * been sent. A replayed change can take other packs than the cached plan
 * showed, so none of them is worked out again on the client (#277).
 */
export async function refreshAfterQueueDrain(
  queryClient: QueryClient
): Promise<void> {
  await queryClient.resumePausedMutations()
  await Promise.all([
    queryClient.invalidateQueries({
      queryKey: currentPlansQueryOptions().queryKey
    }),
    queryClient.invalidateQueries({
      queryKey: freezerPacksQueryOptions().queryKey
    }),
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
  return useMutation({
    mutationFn: startPlan,
    onSuccess: refresh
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
 * Confirms a draft. The plan then takes its packs and boxes out of the
 * freezer (#20), and a draft that overlaps the confirmed plan gives its
 * replaced days' back (#85), so the freezer is re-read too.
 */
export function useConfirmPlan() {
  const refresh = useRefreshPlans()
  return useMutation({
    mutationFn: (plan: Plan) => confirmPlan(plan.id),
    scope: SHOPPING_QUEUE,
    onSuccess: (merged) => {
      // Merging may drop confirmed dinners that were already shopped for.
      reportUnusedBought(merged)
      return refresh()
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
