// What the household may change by hand on a day (#415): the checks that
// `setPlanDaySides` and `swapPlanDays` refuse by, and the choices a plan's
// answers list with them. Part of the plan mock (../mock-api.ts).
//
// A list holds exactly the choices its check accepts, so what is listed and
// what is refused can't differ. Never write a check a second time.
import type { NoCookingSide, SideReplacement } from '@/api/generated/types.gen'
import { ProblemCode } from '@/api/generated/types.gen'
import type { Recipe, SideRef } from '@/features/recipes/api'
import { sameSide, sideRef } from '@/features/recipes/sides'
import type { Plan, PlanDay } from '../api'
import { dayAllows, dayKind } from '../day-kind'
import type { PlanEvent } from '../events-api'
import {
  canHaveWithoutCooking,
  hasNoCooking,
  sideNeedsCooking
} from '../no-cooking'
import {
  type DaySide,
  isLeftoverFriendly,
  sidesProblem,
  usableSides
} from './day-sides'

/** A plan as the checks see it. */
export type ByHand = {
  plan: Plan
  /** The days outside the plan that its leftovers days can eat from. */
  outside: PlanDay[]
  events: PlanEvent[]
  recipes: Recipe[]
  today: string
}

/** Why a change is refused: the 422's detail, and its code when it has one. */
export type Refusal = {
  detail: string
  code?: ProblemCode
}

const dayOf = ({ plan }: ByHand, date: string) =>
  plan.days.find((day) => day.date === date)

const eventsOn = (events: PlanEvent[], date: string) =>
  events.filter((e) => e.date === date)

/** What the day can have done to it, by its kind. */
const allows = (byHand: ByHand, date: string) =>
  dayAllows(dayKind(dayOf(byHand, date)?.dinner, eventsOn(byHand.events, date)))

/** Why a day of the plan can't be edited, if it can't. */
export function notEditable(
  { plan, today }: Pick<ByHand, 'plan' | 'today'>,
  date: string
): string | undefined {
  if (!plan.days.some((day) => day.date === date)) {
    return `${date} is not a day of the plan`
  }
  return date < today ? `${date} has passed` : undefined
}

/** Why a day without cooking can't have the recipe (#342), if it can't. */
export function cookingRefusal(
  { events, recipes }: Pick<ByHand, 'events' | 'recipes'>,
  date: string,
  recipe: Recipe | undefined,
  sides?: readonly SideRef[]
): Refusal | undefined {
  return recipe &&
    hasNoCooking(eventsOn(events, date)) &&
    !canHaveWithoutCooking(recipe, recipes, sides)
    ? {
        detail: `${recipe.name} can't be placed on ${date}: it needs cooking, and the day has a no cooking event.`,
        code: ProblemCode.NEEDS_COOKING
      }
    : undefined
}

/** Why `swapPlanDays` refuses to swap the two days, if it does (#67). */
export function swapRefusal(
  byHand: ByHand,
  from: string,
  to: string
): Refusal | undefined {
  const detail =
    notEditable(byHand, from) ??
    notEditable(byHand, to) ??
    (from === to ? 'from and to are the same day' : undefined) ??
    (allows(byHand, from).swapFrom
      ? undefined
      : `${from} doesn't cook a recipe of its own`) ??
    (allows(byHand, to).swapTo ? undefined : `${to} is decided by its events`)
  if (detail) {
    return {
      detail
    }
  }
  // Only a cooking day's dinner comes back.
  const arriving = (at: string, date: string) => {
    const dinner = dayOf(byHand, date)?.dinner
    return allows(byHand, date).swapFrom
      ? cookingRefusal(
          byHand,
          at,
          byHand.recipes.find((r) => r.id === dinner?.recipeId),
          dinner?.sides
        )
      : undefined
  }
  return arriving(to, from) ?? arriving(from, to)
}

/** The sides of the day that `date` eats from, to eat as leftovers (#341). */
export function sidesCookedFor(byHand: ByHand, date: string): SideRef[] {
  const source = dayOf(byHand, date)?.dinner?.leftoversOf
  return source
    ? ([
        ...byHand.plan.days,
        ...byHand.outside
      ].find((d) => d.date === source)?.dinner?.sides ?? [])
    : []
}

/** Why `setPlanDaySides` refuses to give the day these sides, if it does. */
export function sidesRefusal(
  byHand: ByHand,
  date: string,
  wanted: DaySide[]
): string | undefined {
  const dinner = dayOf(byHand, date)?.dinner
  const recipe = byHand.recipes.find((r) => r.id === dinner?.recipeId)
  return (
    notEditable(byHand, date) ??
    (dinner && allows(byHand, date).side
      ? undefined
      : `${date} has no sides to change`) ??
    sidesProblem(
      wanted,
      recipe ? usableSides(recipe, byHand.recipes) : [],
      dinner?.sides ?? [],
      sidesCookedFor(byHand, date)
    )
  )
}

/**
 * Whether the day can have `choice` instead of its side `side`, while its
 * other sides stay as they are.
 */
function accepts(
  byHand: ByHand,
  date: string,
  side: SideRef,
  choice: DaySide
): boolean {
  const sides = dayOf(byHand, date)?.dinner?.sides ?? []
  return (
    sidesRefusal(byHand, date, [
      ...sides.filter((s) => !sameSide(s, side)),
      choice
    ]) === undefined
  )
}

/** Whether the day can eat its side as leftovers (#430). */
const canBeLeftovers = (byHand: ByHand, date: string, side: SideRef) =>
  accepts(byHand, date, side, {
    ...sideRef(side),
    leftovers: true
  })

/**
 * What the household can do about a side that needs cooking on a day without
 * cooking, while the day's other sides stay as they are.
 */
function waysOut(
  byHand: ByHand,
  date: string,
  side: SideRef
): Required<Pick<NoCookingSide, 'replacements' | 'canBeLeftovers'>> {
  const { recipes } = byHand
  const dinner = dayOf(byHand, date)?.dinner
  const recipe = recipes.find((r) => r.id === dinner?.recipeId)
  const cooked = sidesCookedFor(byHand, date)
  const options = recipe ? usableSides(recipe, recipes) : []
  return {
    // The always served ones first, as a dinner shows its sides.
    replacements: [
      ...options.filter((option) => option.always),
      ...options.filter((option) => !option.always)
    ]
      .filter((option) => !sameSide(option, side))
      .map(
        (option): SideReplacement => ({
          ...sideRef(option),
          leftovers:
            isLeftoverFriendly(option, recipes) &&
            cooked.some((c) => sameSide(c, option))
        })
      )
      .filter(
        (option) =>
          (option.leftovers || !sideNeedsCooking(option, recipes)) &&
          accepts(byHand, date, side, option)
      ),
    canBeLeftovers: canBeLeftovers(byHand, date, side)
  }
}

const withSides = (
  day: PlanDay,
  canBeLeftovers: (side: SideRef) => boolean,
  ways: (side: NoCookingSide) => Partial<NoCookingSide>
): PlanDay => ({
  ...day,
  dinner: day.dinner && {
    ...day.dinner,
    sides: day.dinner.sides.map((side) => ({
      ...side,
      canBeLeftovers: canBeLeftovers(side)
    }))
  },
  brokenRules: day.brokenRules.map((rule) =>
    rule.rule === 'noCooking'
      ? {
          ...rule,
          sides: rule.sides.map((side) => ({
            ...side,
            ...ways(side)
          }))
        }
      : rule
  )
})

/**
 * A plan's days as they are answered: with the days each dinner can be
 * swapped with, whether each side can be leftovers, and the ways out of each
 * that needs cooking. Worked out on every answer, never stored.
 */
export const withChoices = (byHand: ByHand): PlanDay[] =>
  byHand.plan.days.map((day) => ({
    ...withSides(
      day,
      (side) => canBeLeftovers(byHand, day.date, side),
      ({ recipeId }) =>
        waysOut(byHand, day.date, {
          kind: 'recipe',
          recipeId
        })
    ),
    swapDates: byHand.plan.days
      .map(({ date }) => date)
      .filter((to) => !swapRefusal(byHand, day.date, to))
  }))

/** A hand-added day as it is answered: neither endpoint reaches it. */
export const withoutChoices = (day: PlanDay): PlanDay => ({
  ...withSides(
    day,
    () => false,
    () => ({
      replacements: [],
      canBeLeftovers: false
    })
  ),
  swapDates: []
})
