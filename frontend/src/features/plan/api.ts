// PROVISIONAL (#59): the plan endpoints aren't in backend/openapi/peach.yaml
// yet (#58 publishes them). These hand-written types and calls follow the
// contract's conventions from #90 (kebab-case plural paths under /api/v1,
// camelCase JSON, bearer auth, ProblemDetails errors). TODO(#58): once the
// contract is merged, regenerate the client and replace this file's types and
// request functions with the generated ones; the query options and hooks
// below are the only thing the UI imports.
//
// The shape assumed here:
//   GET    /api/v1/plans/current            -> CurrentPlans
//   POST   /api/v1/plans                    StartPlanBody -> 201 Plan (a draft)
//   POST   /api/v1/plans/{planId}/confirm   -> Plan (now active)
//   DELETE /api/v1/plans/{planId}           -> 204 (drafts only)
// PROVISIONAL (#67): plan editing, until #66 publishes it:
//   POST   /api/v1/plans/{planId}/swap      PlanSwap -> Plan
//   POST   /api/v1/plans/{planId}/days/{date}/reroll -> Plan
//   DELETE /api/v1/plans/{planId}/days/{date}/dinner -> Plan
//     PROVISIONAL, asked for in #71's review: takes a day's dinner away.
// PROVISIONAL (#81): a change to the active plan's dinners (swap, re-roll,
// confirm, a day's side, its extra servings, taking a dinner away) also
// answers with `unusedBought`, see
// unused-bought.ts.
// Both work on the draft and the active plan, from today on. A swap moves
// the recipes between two cooking days, or moves a dinner to an empty day;
// events stay on their dates. 422 for a past or locked day (no dinner,
// leftovers), 409 for a re-roll when no other recipe passes the day's rules.
// PROVISIONAL (#71): leftover days, until #70 publishes them:
//   PUT    /api/v1/plans/{planId}/days/{date}/extra  PlanDayExtra -> Plan
// A leftover-friendly dinner can be cooked bigger, and the household picks
// per dinner where the extra goes: a day within FRIDGE_DAYS after it (that
// day eats the leftovers instead of its own dinner), the freezer (freezable
// recipes only), or nowhere. 422 for a past or locked day, a recipe that
// isn't leftover friendly, a day outside the window or with a condition,
// or the freezer for a recipe that isn't freezable. A leftovers day made
// this way (no event) can be re-rolled or take a placed recipe (PUT
// …/dinner from #65): it becomes a cooking day, and its cooking day's extra
// becomes `none`.
// PROVISIONAL (#73): sides in the plan, until #72 publishes them:
//   PUT    /api/v1/plans/{planId}/days/{date}/side  PlanDaySide -> Plan
// Each cooking day's dinner gets one of its recipe's preferred sides, or
// none when it has none. The day's side can be changed to another of them
// or removed, from today on, on days that cook their own recipe; 422 for a
// past or locked day, or a side that isn't one of the recipe's.
// Starting a plan replaces the household's draft, if it has one. It's refused
// with 422 when the period is invalid: the first day before today, the last
// day before the first, or more than 42 days.
//
// PROVISIONAL (#69): every dinner lists the freezer packs it uses
// (`PlanDinner.packs`), assigned for the whole plan at once. The freezer's
// stock is the stash minus what the plans have claimed.
//
// PROVISIONAL (#85): a draft can be started while a plan is confirmed, and
// may overlap it (see the comment on #84). The household has one confirmed
// plan, and confirming the draft merges it in: the draft's days replace the
// confirmed days in its period, the confirmed days after it are kept or
// removed as the draft's keepLaterDinners says, and a gap between them joins
// the plan as days without dinner. Replaced and removed days return their
// packs to the freezer and lose their calendar entries. The draft's gaps
// look back into the confirmed days before it starts.
import {
  queryOptions,
  useMutation,
  useQueryClient
} from '@tanstack/react-query'
import { client } from '@/api/generated/client.gen'
import { freezerPacksQueryOptions } from '@/features/freezer/api'
import { freezerMealsQueryOptions } from '@/features/freezer/meals-api'
import type { PreferredSide } from '@/features/recipes/api'
import {
  SHOPPING_QUEUE,
  shoppingListsQueryOptions
} from '@/features/shopping/api'
import type { CandidateRule } from './slot-picker-api'
import { reportUnusedBought, type WithUnusedBought } from './unused-bought'

/** The longest plan, in days. */
export const MAX_PLAN_DAYS = 42

/** The dinner planned for a day. */
export type PlanDinner = {
  recipeId: string
  servings: number
  /**
   * YYYY-MM-DD of the day the dinner is cooked, when this day eats its
   * leftovers; null for a dinner cooked that day. The cooking day's servings
   * include the leftovers' servings. A leftovers day comes from a "need
   * leftovers" event, or from its cooking day's `extra` (use `day`, #71).
   * PROVISIONAL (#61, #71): assumed, see the comments on #58, #60 and #70.
   */
  leftoversOf: string | null
  /**
   * The ready-made meals a "need leftovers" day eats from the freezer,
   * empty otherwise. `recipeId` is then the first meal's and `servings`
   * their total. PROVISIONAL (#61): assumed, see #58 and #60.
   */
  fromFreezer: FreezerPortion[]
  /**
   * The freezer packs the dinner uses, as the planner assigned them for the
   * whole plan; empty when it uses none. Always empty on a leftovers day
   * (the cooking day has them) and on a day that eats ready-made meals.
   * PROVISIONAL (#69): assumed, see the comment on #68.
   */
  packs: PlannedPack[]
  /**
   * The side served with the dinner: one of the recipe's preferred sides,
   * picked by the planner (preferring one that reuses an ingredient already
   * needed in the plan) or by hand. Null when the recipe has no sides, the
   * side was removed, or the day eats from the freezer. A leftovers day has
   * its cooking day's side. PROVISIONAL (#73): assumed, see the comment on
   * #72.
   */
  side: PreferredSide | null
  /**
   * What happens to the dinner's extra servings (#71), on a cooking day
   * whose recipe is leftover friendly (or whose oversized pack gives extra
   * servings, #19); null on any other day, and on a day a Rester condition
   * takes leftovers from (the condition decides). With "always make
   * leftovers" on, the planner proposes the freezer for a freezable recipe,
   * otherwise the first day that can eat them, otherwise none; with it
   * off, none. `servings` above already includes the extra.
   * PROVISIONAL (#71): assumed, see the comment on #70.
   */
  extra: PlanExtra | null
}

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
 * A freezer pack a dinner uses. A pack is claimed by one dinner of the
 * plan, confirmed or not, and no other dinner can use it (#19).
 */
export type PlannedPack = {
  packId: string
  ingredientId: string
  /** The pack's size, in the ingredient's base unit. */
  size: number
  /**
   * How much the dinner takes from it, in the same unit: the whole pack,
   * except a loose pack the dinner only takes part of (#19).
   */
  amount: number
}

/**
 * How well the freezer covers a recipe, from the stock the plan hasn't
 * claimed: every freezable ingredient (`full`), some (`partial`), or none.
 */
export type FreezerCoverage = 'full' | 'partial' | 'none'

/** A ready-made meal planned for a day, as it was when planned. */
export type FreezerPortion = {
  mealId: string
  recipeId: string
  servings: number
}

export type PlanDay = {
  /** YYYY-MM-DD */
  date: string
  /** `null` when no recipe could be placed on the day. */
  dinner: PlanDinner | null
  /**
   * Set when the planner tried to fill the day and no recipe passed its
   * rules (the No suitable option flag); null otherwise, including a "no
   * dinner" day and a leftovers day with nothing to eat.
   * PROVISIONAL (#63): assumed, see the comment on #62.
   */
  noSuitableOption: NoSuitableOption | null
  /**
   * The rules the day's dinner breaks, after a manual change (a swap, the
   * empty-slot picker, or a kept dinner when the day's events change);
   * empty when it breaks none. The same rules the picker shows (#65).
   * The server works it out on every read, so it follows the other days.
   * Always empty on a leftovers day and a day without a dinner.
   * PROVISIONAL (#67): assumed, see the comment on #66.
   */
  brokenRules: CandidateRule[]
}

/** Why the planner left a day empty. */
export type NoSuitableOption = {
  /**
   * Every rule that ruled out at least one of the day's candidate recipes,
   * in the order of `SlotRule` below. Empty when there was no candidate at all
   * (no main recipes). A special day whose tag no recipe has gets only
   * `special`.
   */
  reasons: SlotRule[]
}

/** A rule that can leave a day empty (#16). */
export type SlotRule =
  | {
      /** The day's "limited time" event. */
      rule: 'limitedTime'
      maxMinutes: number
    }
  | {
      /** The household's longest cooking time for the weekday. */
      rule: 'weekdayTime'
      maxMinutes: number
    }
  | {
      /** No recipe has the special event's tag. */
      rule: 'special'
      tag: string
    }
  | {
      /** The exact-protein gap; the main proteins it ruled out. */
      rule: 'proteinGap'
      ingredientIds: string[]
    }
  | {
      /** The protein-family gap; the families it ruled out. */
      rule: 'proteinFamilyGap'
      proteinFamilyIds: string[]
    }
  | {
      /** The recipe gap. */
      rule: 'recipeGap'
    }

/**
 * A draft is the app's proposal, which we adjust and then confirm. A
 * confirmed plan is active; there is only one, and confirming a draft
 * merges it in (#85).
 */
export type PlanStatus = 'draft' | 'active'

export type Plan = {
  id: string
  /** YYYY-MM-DD */
  firstDay: string
  /** YYYY-MM-DD, included in the plan. */
  lastDay: string
  status: PlanStatus
  /** Every day of the period, in order. */
  days: PlanDay[]
}

export type PlanPeriod = Pick<Plan, 'firstDay' | 'lastDay'>

/** Starting a plan: its period, and what to do with later dinners. */
export type StartPlanBody = PlanPeriod & {
  /**
   * PROVISIONAL (#85): when the confirmed plan runs past the new plan's
   * last day, whether confirming keeps those later dinners (true) or removes
   * them. Default true.
   */
  keepLaterDinners: boolean
}

/**
 * Two plan days to swap, as YYYY-MM-DD. `from` cooks a recipe; `to` cooks
 * one too, or is empty, and then the dinner moves there.
 */
export type PlanSwap = {
  from: string
  to: string
}

/** A day's new side: one of its recipe's preferred sides, or none (#73). */
export type PlanDaySide = {
  side: PreferredSide | null
}

/**
 * The household's plans that still matter: the active plan until its last
 * day has passed, and the draft being worked on.
 */
export type CurrentPlans = {
  active: Plan | null
  /** PROVISIONAL (#85): has `keepLaterDinners` from the start request. */
  draft: (Plan & Pick<StartPlanBody, 'keepLaterDinners'>) | null
}

const bearer = [
  {
    scheme: 'bearer',
    type: 'http'
  }
] as const

export async function getCurrentPlans(): Promise<CurrentPlans> {
  const { data } = await client.get<
    {
      200: CurrentPlans
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/plans/current',
    throwOnError: true
  })
  return data
}

export async function startPlan(body: StartPlanBody): Promise<Plan> {
  const { data } = await client.post<
    {
      201: Plan
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/plans',
    body,
    headers: {
      'Content-Type': 'application/json'
    },
    throwOnError: true
  })
  return data
}

export async function confirmPlan(
  planId: string
): Promise<WithUnusedBought<Plan>> {
  const { data } = await client.post<
    {
      200: WithUnusedBought<Plan>
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/plans/{planId}/confirm',
    path: {
      planId
    },
    throwOnError: true
  })
  return data
}

export async function discardPlan(planId: string): Promise<void> {
  await client.delete<
    {
      204: undefined
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/plans/{planId}',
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
  const { data } = await client.post<
    {
      200: WithUnusedBought<Plan>
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/plans/{planId}/swap',
    path: {
      planId
    },
    body,
    headers: {
      'Content-Type': 'application/json'
    },
    throwOnError: true
  })
  return data
}

export async function rerollPlanDay(
  planId: string,
  date: string
): Promise<WithUnusedBought<Plan>> {
  const { data } = await client.post<
    {
      200: WithUnusedBought<Plan>
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/plans/{planId}/days/{date}/reroll',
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
  const { data } = await client.delete<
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
    throwOnError: true
  })
  return data
}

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
  const { data } = await client.put<
    {
      200: WithUnusedBought<Plan>
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/plans/{planId}/days/{date}/side',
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

export const currentPlansQueryOptions = () =>
  queryOptions({
    queryKey: [
      'plans',
      'current'
    ],
    queryFn: getCurrentPlans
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

/** Asks the app for a proposal for the period, replacing any draft. */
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
 * Confirms a draft. A draft that overlaps the confirmed plan replaces or
 * removes its days, which returns packs to the freezer (#85), so the
 * freezer is re-read too.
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
