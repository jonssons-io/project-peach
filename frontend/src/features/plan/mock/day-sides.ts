// Which sides each planned day has, and how much of each (#73, #338, #341).
// Part of the plan mock (../mock-api.ts), following "Sides" and "Sides on days
// that eat leftovers" in the contract's `Plan`.
//
// A cooking day gets every side its recipe is always served with and one of
// the varied ones. A leftovers day starts with its cooking day's sides: a
// leftover-friendly side recipe is eaten as leftovers, and any other side is
// made that day. A freezer day makes its first meal's recipe's sides. Every
// day keeps its sides while it eats the same recipe from the same source.
import type {
  NoCookingSide,
  PlanSide,
  TimeRuleSide
} from '@/api/generated/types.gen'
import {
  type PreferredSide,
  type Recipe,
  type SideRef,
  sideKey
} from '@/features/recipes/api'
import {
  planSide,
  sameSide,
  sideLines,
  sideMinutes,
  sideRef
} from '@/features/recipes/sides'
import type { Plan, PlanDay, PlanDinner } from '../api'
import { sidesWithoutCooking } from '../no-cooking'

/** A side of a day; `leftovers` left out is false. */
export type DaySide = SideRef & {
  leftovers?: boolean | null
}

type DinnerSource = 'cooking' | 'leftovers' | 'freezer'

/** A day's sides, with the recipe and the kind of dinner they were picked for. */
export type KeptSide = {
  recipeId: string | null
  /** `cooking` when left out. */
  source?: DinnerSource
  sides: DaySide[]
}

type Day = Pick<PlanDay, 'date' | 'dinner'>

const sourceOf = (dinner: PlanDinner): DinnerSource =>
  dinner.leftoversOf
    ? 'leftovers'
    : dinner.fromFreezer.length > 0
      ? 'freezer'
      : 'cooking'

/**
 * The sides a leftovers day eats as leftovers that its cooking day no longer
 * has: not served, but back when the cooking day has them again. By the day's
 * `sides`, as the contract's answer has no place for them.
 */
const waiting = new WeakMap<readonly PlanSide[], DaySide[]>()

/** Each day's sides, for keeping them with its recipe (#73). */
export function keepSides(plan: Pick<Plan, 'days'>): Map<string, KeptSide> {
  return new Map(
    plan.days.flatMap(({ date, dinner }) =>
      dinner
        ? [
            [
              date,
              {
                recipeId: dinner.recipeId,
                source: sourceOf(dinner),
                sides: [
                  ...dinner.sides,
                  ...(waiting.get(dinner.sides) ?? [])
                ]
              }
            ] as const
          ]
        : []
    )
  )
}

/**
 * A recipe's sides the planner can use: an ingredient, or a side recipe
 * that still exists.
 */
export function usableSides(
  recipe: Recipe,
  recipes: Recipe[]
): PreferredSide[] {
  return recipe.sides.filter(
    (side) =>
      side.kind === 'ingredient' ||
      recipes.some((r) => r.id === side.recipeId && r.isSide)
  )
}

/** Whether a side is a leftover-friendly side recipe. */
export const isLeftoverFriendly = (side: SideRef, recipes: Recipe[]) =>
  side.kind === 'recipe' &&
  recipes.some((r) => r.id === side.recipeId && r.leftoverFriendly)

/**
 * The varied sides a cooking day may get (#362): those that fit its time
 * limit, or the quickest when none does.
 */
function variedFor(
  varied: PreferredSide[],
  limit: number | null,
  recipes: Recipe[]
): PreferredSide[] {
  const fitting = varied.filter((side) => fitsIn(side, limit, recipes))
  if (fitting.length > 0) return fitting
  const minutes = varied.map((side) => sideMinutes(side, recipes))
  return varied.filter((_, i) => minutes[i] === Math.min(...minutes))
}

/**
 * The sides that count for the time of a recipe before its varied side is
 * picked (#362): the always served ones, and the quickest of the varied when
 * none of them fits. When one fits, the day gets that one.
 */
export function broughtSides(
  recipe: Recipe,
  limit: number | null,
  recipes: Recipe[]
): SideRef[] {
  const options = usableSides(recipe, recipes)
  const [varied] = variedFor(
    options.filter((side) => !side.always),
    limit,
    recipes
  )
  return [
    ...options.filter((side) => side.always),
    ...(varied && !fitsIn(varied, limit, recipes)
      ? [
          varied
        ]
      : [])
  ]
}

const fitsIn = (side: SideRef, limit: number | null, recipes: Recipe[]) =>
  limit === null || sideMinutes(side, recipes) <= limit

/**
 * Whether the planner can make a leftovers day of `recipe` with this time
 * limit: not when a side the day would have to make takes longer. `cooked` is
 * the cooking day's sides, when they are already decided. When they aren't,
 * a varied side counts as one to make unless all of them are leftover friendly.
 */
export function leftoversFit(
  recipe: Recipe,
  recipes: Recipe[],
  limit: number | null,
  cooked?: SideRef[]
): boolean {
  const options = usableSides(recipe, recipes)
  const served = options.filter(
    (side) => !cooked || cooked.some((c) => sameSide(c, side))
  )
  const friendly = (side: SideRef) => isLeftoverFriendly(side, recipes)
  const fits = (side: SideRef) => fitsIn(side, limit, recipes)
  const variedServed = served.filter((side) => !side.always)
  const eatsVaried = cooked
    ? variedServed.some(friendly)
    : variedServed.every(friendly)
  return (
    served.every((side) => !side.always || friendly(side) || fits(side)) &&
    (variedServed.length === 0 ||
      eatsVaried ||
      options.some((side) => !side.always && fits(side)))
  )
}

/**
 * Whether a day without cooking can eat the recipe's leftovers (#342).
 * `cooked` is the cooking day's sides, when they are already decided. `had` is
 * the day as it was: the sides it has for this recipe are what counts, so one
 * switched to leftovers, or removed, rules nothing out.
 */
export function leftoversWithoutCooking(
  recipe: Recipe,
  recipes: Recipe[],
  cooked?: SideRef[],
  had?: KeptSide
): boolean {
  const made =
    had?.source === 'leftovers' && had.recipeId === recipe.id
      ? had.sides.filter((side) => !side.leftovers)
      : usableSides(recipe, recipes).filter(
          (side) =>
            (!cooked || cooked.some((c) => sameSide(c, side))) &&
            !isLeftoverFriendly(side, recipes)
        )
  return sidesWithoutCooking(recipe, made, recipes)
}

/**
 * The sides a dinner has when it comes to a day without cooking, or its day
 * becomes one (#342): a varied side that needs cooking is swapped for one that
 * doesn't, when the recipe has one.
 */
export const keptWithoutCooking = (
  kept: KeptSide,
  recipes: Recipe[]
): KeptSide => keptWithin(kept, 0, recipes)

/**
 * The same for a day whose longest cooking time is `limit` minutes (#379): a
 * varied side the day makes that takes longer is swapped for one that fits.
 */
export function keptWithin(
  kept: KeptSide,
  limit: number,
  recipes: Recipe[],
  random: () => number = Math.random
): KeptSide {
  const recipe = recipes.find((r) => r.id === kept.recipeId)
  if (!recipe) return kept
  const varied = usableSides(recipe, recipes).filter((side) => !side.always)
  const tooSlow = kept.sides.filter(
    (side) =>
      !side.leftovers &&
      varied.some((v) => sameSide(v, side)) &&
      !fitsIn(side, limit, recipes)
  )
  const options = varied.filter((side) => fitsIn(side, limit, recipes))
  if (tooSlow.length === 0 || options.length === 0) return kept
  return {
    ...kept,
    sides: [
      ...kept.sides.filter((side) => !tooSlow.includes(side)),
      sideRef(options[Math.floor(random() * options.length)])
    ]
  }
}

type ServeOptions = {
  recipes: Recipe[]
  kept: Map<string, KeptSide>
  random: () => number
  /** The day's longest cooking time (0 without cooking), or null without one. */
  limitOn: (date: string) => number | null
  /** Whether nothing that needs cooking is made on the day (#342). */
  noCooking?: (date: string) => boolean
  /** Whether the planner gave the day its ready-made meals, and no event. */
  plannerChose: (date: string) => boolean
  /** Cooking days outside `days` that a leftovers day can eat from. */
  outside?: Day[]
}

type Served = {
  side: PreferredSide
  leftovers: boolean
}

/** Gives each day its sides, in date order, with their amounts. */
export function serveSides(
  days: Day[],
  {
    recipes,
    kept,
    random,
    limitOn,
    noCooking = () => false,
    plannerChose,
    outside = []
  }: ServeOptions
): void {
  const recipeOf = (id: string | null) => recipes.find((r) => r.id === id)
  const friendly = (side: SideRef) => isLeftoverFriendly(side, recipes)
  const ingredientsOf = (side: PreferredSide, main: Recipe) =>
    sideLines(side, main, main.servings, recipes).map(
      (line) => line.ingredientId
    )
  // What the plan already needs: the dinners and their always sides, and per
  // day what the varied sides picked so far bring.
  const needed = new Set(
    days.flatMap(({ dinner }) => {
      const recipe = recipeOf(dinner?.recipeId ?? null)
      if (!dinner || !recipe || dinner.leftoversOf) return []
      return [
        ...(sourceOf(dinner) === 'cooking'
          ? recipe.lines.map((line) => line.ingredientId)
          : []),
        ...usableSides(recipe, recipes)
          .filter((side) => side.always)
          .flatMap((side) => ingredientsOf(side, recipe))
      ]
    })
  )
  const variedOn = new Map<string, string[]>()

  const served = new Map<string, Served[]>()
  for (const { date, dinner } of days) {
    const recipe = recipeOf(dinner?.recipeId ?? null)
    if (!dinner || !recipe) continue
    const source = sourceOf(dinner)
    const options = usableSides(recipe, recipes)
    const always = options.filter((side) => side.always)
    const varied = options.filter((side) => !side.always)
    const fits = (side: SideRef) => fitsIn(side, limitOn(date), recipes)
    const keep = kept.get(date)
    const keeps =
      keep?.recipeId === dinner.recipeId &&
      (keep.source ?? 'cooking') === source
        ? options.flatMap((side): Served[] => {
            const had = keep.sides.find((s) => sameSide(s, side))
            return had
              ? [
                  {
                    side,
                    leftovers: had.leftovers ?? false
                  }
                ]
              : []
          })
        : undefined
    const fresh = (side: PreferredSide): Served => ({
      side,
      leftovers: false
    })
    /** One of the varied sides, preferring one the plan already needs. */
    const pick = (from: PreferredSide[], except?: string): Served[] => {
      const reusing = from.filter((side) =>
        ingredientsOf(side, recipe).some(
          (id) =>
            needed.has(id) ||
            [
              ...variedOn
            ].some(([day, ids]) => day !== except && ids.includes(id))
        )
      )
      const pool = reusing.length > 0 ? reusing : from
      return pool.length > 0
        ? [
            fresh(pool[Math.floor(random() * pool.length)])
          ]
        : []
    }
    const fitting = varied.filter(fits)

    let has: Served[]
    let gone: Served[] = []
    if (source === 'leftovers') {
      const from = dinner.leftoversOf as string
      const cooked: SideRef[] =
        served.get(from)?.map(({ side }) => side) ??
        outside.find((day) => day.date === from)?.dinner?.sides ??
        []
      const isCooked = (side: SideRef) => cooked.some((c) => sameSide(c, side))
      const startVaried = (): Served[] => {
        const there = varied.filter(isCooked)
        const eaten = there.filter(friendly)
        if (there.length === 0) return []
        return eaten.length > 0
          ? eaten.map((side) => ({
              side,
              leftovers: true
            }))
          : pick(fitting.length > 0 ? fitting : varied, from)
      }
      if (keeps) {
        has = keeps.filter((s) => !s.leftovers || isCooked(s.side))
        gone = keeps.filter((s) => !has.includes(s))
        // Another varied side in its place on the cooking day: it starts again.
        if (gone.some((s) => !s.side.always) && varied.some(isCooked)) {
          gone = gone.filter((s) => s.side.always)
          if (!has.some((s) => !s.side.always)) has.push(...startVaried())
        }
      } else {
        has = [
          ...always.filter(isCooked).map((side) => ({
            side,
            leftovers: friendly(side)
          })),
          ...startVaried()
        ]
      }
    } else if (keeps) {
      // Several varied when an always side was made varied on the recipe
      // (#337). A side added to the recipe later doesn't join the day.
      has = keeps.map((s) => fresh(s.side))
    } else if (source === 'freezer') {
      // A side is never left out of a day without cooking (#342).
      has =
        plannerChose(date) && !noCooking(date)
          ? [
              ...always.filter(fits).map(fresh),
              ...pick(fitting)
            ]
          : [
              ...always.map(fresh),
              ...pick(fitting.length > 0 ? fitting : varied)
            ]
    } else {
      has = [
        ...always.map(fresh),
        ...pick(variedFor(varied, limitOn(date), recipes))
      ]
    }
    // The always sides first, then the varied, each in the recipe's order.
    has = [
      ...always,
      ...varied
    ].flatMap((side) => has.find((s) => s.side === side) ?? [])
    served.set(date, has)
    variedOn.set(
      date,
      has
        .filter((s) => !s.side.always && !s.leftovers)
        .flatMap((s) => ingredientsOf(s.side, recipe))
    )
    // Before the amounts, which look at who eats what.
    dinner.sides = has.map((s) => planSide(s.side, recipe, 0, s.leftovers))
    if (gone.length > 0) {
      waiting.set(
        dinner.sides,
        gone.map((s) => ({
          ...sideRef(s.side),
          leftovers: true
        }))
      )
    }
    const firstVaried = has.find((s) => !s.side.always)
    // Deprecated, but still in the answer: the first varied side.
    dinner.side = firstVaried ? sideRef(firstVaried.side) : null
  }

  for (const day of days) {
    const { dinner } = day
    if (!dinner) continue
    const eaters = days.filter((d) => d.dinner?.leftoversOf === day.date)
    const own =
      dinner.servings -
      (dinner.extra?.use === 'freezer' ? dinner.extra.servings : 0) -
      eaters.reduce((sum, d) => sum + (d.dinner?.servings ?? 0), 0)
    setAmounts(dinner, own, eaters, recipeOf(dinner.recipeId))
  }
}

/**
 * Works out how much of each side a dinner has: for its `own` servings and
 * those of each leftovers day (`eaters`) that eats the side as leftovers.
 */
function setAmounts(
  dinner: PlanDinner,
  own: number,
  eaters: Day[],
  recipe: Recipe | undefined
): void {
  const before = dinner.sides
  dinner.sides = before.flatMap((has) => {
    const side = recipe?.sides.find((s) => sameSide(s, has))
    if (!recipe || !side) return []
    const servings = eaters
      .filter((d) =>
        d.dinner?.sides.some((s) => s.leftovers && sameSide(s, side))
      )
      .reduce((sum, d) => sum + (d.dinner?.servings ?? 0), own)
    return [
      planSide(side, recipe, servings, has.leftovers)
    ]
  })
  const gone = waiting.get(before)
  if (gone) waiting.set(dinner.sides, gone)
}

/**
 * A dinner added by hand outside the plan, cooked bigger for the plan's
 * leftovers days that eat from it. The day itself when none does.
 */
export function cookedFor<D extends Day>(
  day: D,
  planDays: Day[],
  recipes: Recipe[]
): D {
  const eaters = planDays.filter((d) => d.dinner?.leftoversOf === day.date)
  if (!day.dinner || eaters.length === 0) return day
  const dinner = {
    ...day.dinner,
    // As on any day that an event takes leftovers from.
    extra: null,
    servings: eaters.reduce(
      (sum, d) => sum + (d.dinner?.servings ?? 0),
      day.dinner.servings
    )
  }
  setAmounts(
    dinner,
    day.dinner.servings,
    eaters,
    recipes.find((r) => r.id === dinner.recipeId)
  )
  return {
    ...day,
    dinner
  }
}

/**
 * The side recipe that takes longest of the `sides` a day makes, when it takes
 * longer than `mainMinutes`: the first when several take as long.
 */
export function slowestSide(
  sides: readonly DaySide[],
  mainMinutes: number,
  recipes: Recipe[]
): TimeRuleSide | undefined {
  let slowest: TimeRuleSide | undefined
  for (const side of sides) {
    if (side.kind !== 'recipe' || side.leftovers) continue
    const minutes = sideMinutes(side, recipes)
    if (minutes > (slowest?.cookingMinutes ?? mainMinutes)) {
      slowest = {
        recipeId: side.recipeId,
        cookingMinutes: minutes
      }
    }
  }
  return slowest
}

/** The side recipes the dinner's day makes that need cooking, in its order (#342). */
export function cookedSides(
  dinner: PlanDinner,
  recipes: Recipe[]
): NoCookingSide[] {
  return dinner.sides.flatMap((side) => {
    if (side.kind !== 'recipe' || side.leftovers) return []
    const minutes = recipes.find((r) => r.id === side.recipeId)?.cookingMinutes
    return minutes
      ? [
          {
            recipeId: side.recipeId,
            cookingMinutes: minutes
          }
        ]
      : []
  })
}

/**
 * Why a day can't have the sides `wanted` (#338), of the recipe's `options`.
 * Varied sides it already has (`current`) may all stay, and only a side the
 * cooking day has (`cooked`) can be eaten as leftovers.
 */
export function sidesProblem(
  wanted: DaySide[],
  options: PreferredSide[],
  current: SideRef[],
  cooked: SideRef[] = []
): string | undefined {
  if (!Array.isArray(wanted)) return 'sides is required.'
  if (new Set(wanted.map(sideKey)).size !== wanted.length) {
    return 'a side is listed twice.'
  }
  const picked = wanted.map((side) =>
    options.find((option) => sameSide(option, side))
  )
  if (picked.includes(undefined)) {
    return 'every side must be one of the recipe’s preferred sides.'
  }
  if (
    wanted.some(
      (side) => side.leftovers && !cooked.some((c) => sameSide(c, side))
    )
  ) {
    return 'only a side the cooking day has can be eaten as leftovers.'
  }
  const varied = picked.filter((side) => side && !side.always)
  return varied.length > 1 &&
    !varied.every((side) => side && current.some((c) => sameSide(c, side)))
    ? 'only one varied side can be served.'
    : undefined
}

/**
 * The sides sent for a day, each with whether it is leftovers: as sent, else
 * as the day has it, else as on a new leftovers day.
 */
export function chosenSides(
  wanted: DaySide[],
  current: PlanSide[],
  cooked: SideRef[],
  recipes: Recipe[]
): DaySide[] {
  return wanted.map((side) => ({
    ...sideRef(side),
    leftovers:
      side.leftovers ??
      current.find((c) => sameSide(c, side))?.leftovers ??
      (isLeftoverFriendly(side, recipes) &&
        cooked.some((c) => sameSide(c, side)))
  }))
}

/**
 * The day's sides (`current`) after the deprecated route sets `side`: its
 * always sides stay, and `side` takes the place of every varied one. An
 * always side it already has changes nothing.
 */
export function withVariedSide(
  current: PlanDinner['sides'],
  side: SideRef | null
): SideRef[] {
  if (!side) return current.filter((s) => s.always)
  if (current.some((s) => s.always && sameSide(s, side))) return current
  return [
    ...current.filter((s) => s.always),
    side
  ]
}
