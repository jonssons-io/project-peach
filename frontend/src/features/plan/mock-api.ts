// PROVISIONAL (#59): an in-memory stand-in for the plan endpoints until the
// backend (#58) serves them. TODO(#58): delete with the provisional api.ts.
// It is loaded only when VITE_MOCK_API=true (see src/api/mocks.ts). Plans
// live for the page's lifetime and reset on reload.
//
// The generator is a simple stand-in for the real one: each day gets a
// random recipe that passes the day's events (#61), the weekday's longest
// cooking time and the recipe, exact-protein and protein-family gaps, at
// the default servings or the event's. The gaps look back into the
// previous plan and the confirmed days before the period. A day where no
// recipe passes stays empty, flagged No suitable option with the rules that
// ruled recipes out (#63).
//
// Plan editing (#67): a swap or a re-roll keeps every other day, and each
// cooking day lists the rules its dinner breaks, worked out again on every
// read as the backend does.
//
// Freezer-aware planning (#69): packs are assigned to the dinners on every
// read (mock/pack-assignment.ts), the active plan first, then the draft from
// what's left. The planner doesn't prefer covered recipes yet; the picker
// ranks by coverage and can keep proteins with an unclaimed pack.
//
// Sides (#73, #338, #341): each day gets sides of its own, and keeps them on
// later reads and edits (mock/day-sides.ts).
//
// Leftover days (#71): a leftover-friendly dinner has an `extra`, where its
// extra servings go: a day within FRIDGE_DAYS after it, the freezer, or
// nowhere. With "Laga dubbelt av restvänliga recept" on, the planner proposes the
// freezer for a freezable recipe, otherwise the first free day, otherwise
// none; with it off, none. A newly placed dinner's extra then follows its
// freezer pack (#411, mock/settle-extra.ts). The choice and its servings are
// kept while the day keeps its recipe.
//
// Days without cooking (#342): a day with a `noCooking` event that is proposed
// gets leftovers, then ready-made meals, then a main that takes 0 minutes.
//
// A changed event (#379) keeps the day's dinner, with its sides, extra and
// leftovers day, unless it makes another one necessary (mock/keeps-dinner.ts).
import {
  type CurrentPlansWithUnusedBought,
  type PlanDayWithUnusedBought,
  type PlanWithUnusedBought,
  ProblemCode,
  type UnusedBoughtAnswer
} from '@/api/generated/types.gen'
import type { FreezerPack } from '@/features/freezer/api'
import type { FreezerMeal } from '@/features/freezer/meals-api'
import type { Ingredient } from '@/features/ingredients/api'
import { type Recipe, type SideRef, sideKey } from '@/features/recipes/api'
import {
  pickMainProtein,
  proteinIngredients,
  sameTag
} from '@/features/recipes/protein'
import { readMockSettings } from '@/features/settings/mock-api'
import { type HouseholdSettings, WEEKDAYS } from '@/features/settings/settings'
import {
  type CurrentPlans,
  MAX_PLAN_DAYS,
  type NoSuitableOption,
  type Plan,
  type PlanDay,
  type PlanDayExtra,
  type PlanDaySides,
  type PlanExtra,
  type PlanPeriod,
  type PlanSwap,
  type SlotRule,
  type StartPlanBody
} from './api'
import {
  addDays,
  daysBetween,
  daysOf,
  isDay,
  periodLength,
  today,
  weekdayIndex
} from './dates'
import { type DayKind, dayAllows, dayKind, decidingEvent } from './day-kind'
import type { CandidateRule, SlotCandidate } from './days-api'
import type { PlanEvent, PlanEventKind } from './events-api'
import { FRIDGE_DAYS, leftoversDaysFor } from './leftovers'
import { clearedPlans } from './mock/clear'
import {
  broughtSides,
  chosenSides,
  cookedFor,
  cookedSides,
  type DaySide,
  type KeptSide,
  keepSides,
  keptWithoutCooking,
  leftoversFit,
  leftoversWithoutCooking,
  serveSides,
  sidesProblem,
  slowestSide,
  usableSides
} from './mock/day-sides'
import { dayRules, keptDinner } from './mock/keeps-dinner'
import { suggestPlanLength } from './mock/length-suggestion'
import {
  assignPacks,
  COVERAGE_RANK,
  claimPacks,
  coverageOf,
  packServings,
  type Stock,
  stockOf
} from './mock/pack-assignment'
import { MEAL_MAX, settleExtra } from './mock/settle-extra'
import {
  canHaveWithoutCooking,
  hasNoCooking,
  mayEatExtra,
  sidesWithoutCooking
} from './no-cooking'
import { mergePlans } from './overlap'

function problem(
  status: number,
  title: string,
  detail: string,
  code?: ProblemCode
) {
  return Response.json(
    {
      status,
      title,
      detail,
      ...(code
        ? {
            code
          }
        : {})
    },
    {
      status,
      headers: {
        'Content-Type': 'application/problem+json'
      }
    }
  )
}

export function invalidPeriod(
  period: PlanPeriod,
  todayDay: string
): string | undefined {
  if (!isDay(period.firstDay ?? '') || !isDay(period.lastDay ?? '')) {
    return 'firstDay and lastDay must be dates as YYYY-MM-DD'
  }
  if (period.firstDay < todayDay) return 'firstDay is before today'
  if (period.lastDay < period.firstDay) return 'lastDay is before firstDay'
  if (periodLength(period.firstDay, period.lastDay) > MAX_PLAN_DAYS) {
    return `a plan has at most ${MAX_PLAN_DAYS} days`
  }
  return undefined
}

type GenerateOptions = {
  recipes: Recipe[]
  settings: HouseholdSettings
  /** Days already planned before this period, for the recipe gap. */
  earlier: PlanDay[]
  /** The household's events on the period's days. */
  events?: PlanEvent[]
  /** The ready-made meals in the freezer, for leftovers from it. */
  meals?: FreezerMeal[]
  /** The ingredients, for each recipe's main protein and its family. */
  ingredients?: Ingredient[]
  /**
   * Recipes to keep, by date: a recipe id, an empty day's flag, null for
   * an empty day without one, or a leftovers day the planner made (#71).
   * Days not listed get a new proposal; a day an event decides (leftovers,
   * no dinner) is worked out from its events.
   */
  keep?: Map<string, KeptDay>
  /**
   * Where a cooking day's extra servings go, by date (#71), kept while the
   * day keeps the same recipe. Other leftover-friendly days get the
   * planner's proposal.
   */
  extras?: Map<string, KeptExtra>
  /** Today, the first day a leftovers day can be (#71). */
  today?: string
  /** A recipe a day mustn't get, by date: its dinner before a re-roll. */
  exclude?: Map<string, string>
  /**
   * Re-rolled days that may look at the freezer again (#240): a re-rolled
   * planner freezer day, which never gets the recipe it had back.
   */
  refreeze?: Set<string>
  /** The day a recipe was just placed on: its extra is proposed anew. */
  placed?: string
  /** Kept days that a day without cooking can't eat from (#342). */
  notFrom?: Set<string>
  /**
   * Sides to keep, by date (#73). A day keeps its sides while it cooks the
   * same recipe and they are still the recipe's; otherwise it gets new ones.
   */
  sides?: Map<string, KeptSide>
  /**
   * Days before the period that a Rester condition can take from: the ones of
   * the plan it merges into, and the dinners added by hand (#341).
   */
  outside?: PlanDay[]
  /**
   * The freezer's stock that every day but the newly placed ones leaves, which
   * those days' extras follow (#411). Read only when a day gets a new dinner.
   */
  stock?: () => Stock
  random?: () => number
}

/**
 * What a day keeps when the plan is worked out again: its recipe, its
 * empty day's flag, or null for an empty day without one. A leftovers day
 * isn't kept: its cooking day's extra (#71) or its event decides it.
 */
export type KeptDay = string | NoSuitableOption | null | KeptBoxes

/**
 * The ready-made meals the planner chose for a day (#240), kept on later
 * reads and edits while they are still free. The backend keeps
 * the choice itself.
 */
export type KeptBoxes = {
  mealIds: string[]
}

/** A cooking day's choice for its extra servings, with its recipe (#71). */
export type KeptExtra = {
  recipeId: string | null
  choice: PlanDayExtra
  /**
   * The extra servings. They stay when an event changes the dinner's own
   * (#379); left out, they are the dinner's own for the freezer, and the
   * eating day's own for a day.
   */
  servings?: number
}

/** The day's time rule, about a side when one takes longest (#362). */
type TimeRule = Extract<
  SlotRule,
  {
    rule: 'limitedTime' | 'weekdayTime'
  }
>

/** A dinner the gaps count: its day and recipe. */
type Planned = {
  date: string
  recipeId: string
}

type RuleCheckerOptions = {
  recipes: Recipe[]
  settings: HouseholdSettings
  events: PlanEvent[]
  ingredients: Ingredient[]
  /** The dinners planned so far; may grow while the checker is in use. */
  planned: Planned[]
}

/**
 * The slot-emptying rules (#16) for one recipe on one day: the day's time
 * limits and the recipe, exact-protein and protein-family gaps. Shared by
 * the generator and the empty-slot picker (#65).
 */
export function ruleChecker({
  recipes,
  settings,
  events,
  ingredients,
  planned
}: RuleCheckerOptions) {
  const eventsOn = (date: string) => events.filter((e) => e.date === date)

  // Each recipe's main protein and its family, worked out once.
  const proteinOf = new Map(
    recipes.map((recipe) => {
      const ingredient = pickMainProtein(
        proteinIngredients(
          recipe.lines.map((line) => line.ingredientId),
          ingredients
        ),
        recipe.mainProteinIngredientId
      )
      return [
        recipe.id,
        ingredient
          ? {
              ingredientId: ingredient.id,
              familyId: ingredient.proteinFamilyId ?? null
            }
          : undefined
      ]
    })
  )

  /**
   * Whether a recipe matching `matches` is planned less than `gap` days
   * away: a gap of N lets it come back N days later (the contract, #62).
   */
  const plannedNear = (
    date: string,
    gap: number,
    matches: (recipeId: string) => boolean
  ) =>
    planned.some(
      (p) =>
        p.date !== date &&
        Math.abs(daysBetween(p.date, date)) < gap &&
        matches(p.recipeId)
    )

  const limitOn = (date: string) => {
    const limit = eventsOn(date).find((e) => e.kind === 'limitedTime')
    return limit?.kind === 'limitedTime' ? limit.maxMinutes : null
  }
  // A time limit condition replaces the weekday's limit, up or down (#67). A
  // day without cooking has a stricter rule of its own (#342).
  const weekdayMaxOn = (date: string) =>
    limitOn(date) !== null || hasNoCooking(eventsOn(date))
      ? null
      : (settings.maxCookingMinutes[WEEKDAYS[weekdayIndex(date)]] ?? null)

  /** The day's longest cooking time: its condition's, else the weekday's. */
  const timeLimitOn = (date: string) => limitOn(date) ?? weekdayMaxOn(date)

  /**
   * The day's time rule, when the longest of its main (0 without one) and the
   * `sides` it makes is over the limit. They are cooked at the same time, so
   * their times are never added (#362).
   */
  const timeRule = (
    date: string,
    mainMinutes: number,
    sides: readonly DaySide[]
  ): TimeRule | undefined => {
    const maxMinutes = timeLimitOn(date)
    const side = slowestSide(sides, mainMinutes, recipes)
    if (
      maxMinutes === null ||
      (side?.cookingMinutes ?? mainMinutes) <= maxMinutes
    ) {
      return undefined
    }
    return {
      rule: limitOn(date) !== null ? 'limitedTime' : 'weekdayTime',
      maxMinutes,
      ...(side
        ? {
            side
          }
        : {})
    }
  }

  /**
   * The rules a candidate recipe breaks on the day. `made` is the sides the
   * day has; without it, those the recipe would bring count.
   */
  const broken = (
    recipe: Recipe,
    date: string,
    made: readonly DaySide[] = broughtSides(recipe, timeLimitOn(date), recipes)
  ) => {
    const protein = proteinOf.get(recipe.id)
    return {
      time: timeRule(date, recipe.cookingMinutes, made),
      // Recipes without a protein skip the protein gaps.
      proteinGap:
        protein !== undefined &&
        plannedNear(
          date,
          settings.proteinGapDays,
          (id) => proteinOf.get(id)?.ingredientId === protein.ingredientId
        ),
      proteinFamilyGap:
        !!protein?.familyId &&
        plannedNear(
          date,
          settings.proteinFamilyGapDays,
          (id) => proteinOf.get(id)?.familyId === protein.familyId
        ),
      recipeGap: plannedNear(
        date,
        // A favourite has a gap of its own, shorter or longer (#327).
        recipe.favourite
          ? settings.favouriteRecipeGapDays
          : settings.recipeGapDays,
        (id) => id === recipe.id
      )
    }
  }

  return {
    proteinOf,
    timeLimitOn,
    timeRule,
    broken
  }
}

/** Of the `free` boxes, those of one recipe that cover the servings, or none. */
function coveringBoxes(
  free: FreezerMeal[],
  servings: number
): FreezerMeal[] | undefined {
  const byRecipe = new Map<string, FreezerMeal[]>()
  for (const meal of free) {
    byRecipe.set(meal.recipeId, [
      ...(byRecipe.get(meal.recipeId) ?? []),
      meal
    ])
  }
  let best: FreezerMeal[] | undefined
  for (const list of byRecipe.values()) {
    const oldest = [
      ...list
    ].sort((a, b) => a.addedOn.localeCompare(b.addedOn))
    // One box that covers it, else the oldest boxes until they do.
    let chosen: FreezerMeal[] | undefined = oldest.find(
      (m) => m.servings >= servings
    )
      ? [
          oldest.find((m) => m.servings >= servings) as FreezerMeal
        ]
      : undefined
    if (!chosen) {
      const picked: FreezerMeal[] = []
      let total = 0
      for (const meal of oldest) {
        picked.push(meal)
        total += meal.servings
        if (total >= servings) break
      }
      chosen = total >= servings ? picked : undefined
    }
    if (
      chosen &&
      (!best ||
        chosen.length < best.length ||
        (chosen.length === best.length && chosen[0].addedOn < best[0].addedOn))
    ) {
      best = chosen
    }
  }
  return best
}

/**
 * Fills each day with a main recipe that passes the day's events and the
 * recipe gap, or leaves it empty. Side recipes are never planned as a
 * dinner by themselves, and a recipe with a special tag only on a special
 * day with that tag. A "need leftovers" day eats an earlier day's dinner,
 * which is cooked bigger to cover it, or ready-made meals from the freezer.
 */
export function generateDays(
  period: PlanPeriod,
  {
    recipes,
    settings,
    earlier,
    events = [],
    meals = [],
    ingredients = [],
    keep = new Map(),
    exclude = new Map(),
    refreeze = new Set(),
    placed,
    notFrom = new Set(),
    sides = new Map(),
    extras = new Map(),
    outside = [],
    stock,
    today: todayDay = '',
    random = Math.random
  }: GenerateOptions
): PlanDay[] {
  const mains = recipes.filter((recipe) => !recipe.isSide)
  const dates = daysOf(period.firstDay, period.lastDay)
  const eventsOn = (date: string) => events.filter((e) => e.date === date)
  const has = (date: string, kind: PlanEventKind) =>
    eventsOn(date).some((e) => e.kind === kind)

  // Recipes planned so far, for the gap: earlier days and the kept days.
  const planned: Planned[] = [
    ...earlier.flatMap((day) =>
      day.dinner?.recipeId && !day.dinner.leftoversOf
        ? [
            {
              date: day.date,
              recipeId: day.dinner.recipeId
            }
          ]
        : []
    ),
    ...[
      ...keep
    ].flatMap(([date, recipeId]) =>
      typeof recipeId === 'string' &&
      dates.includes(date) &&
      !has(date, 'noDinner') &&
      !has(date, 'needLeftovers')
        ? [
            {
              date,
              recipeId
            }
          ]
        : []
    )
  ]

  const checker = ruleChecker({
    recipes,
    settings,
    events,
    ingredients,
    planned
  })
  const { proteinOf, timeLimitOn, timeRule, broken } = checker
  const noCooking = (date: string) => has(date, 'noCooking')

  /** Why no candidate passed on the day: each rule that ruled one out. */
  const reasonsFor = (
    date: string,
    candidates: Recipe[],
    specialTag: string | undefined
  ): NoSuitableOption => {
    if (specialTag !== undefined && candidates.length === 0) {
      return {
        reasons: [
          {
            rule: 'special',
            tag: specialTag
          }
        ]
      }
    }
    const results = candidates.map((recipe) => ({
      protein: proteinOf.get(recipe.id),
      broken: broken(recipe, date)
    }))
    const unique = (ids: (string | null | undefined)[]) => [
      ...new Set(ids.filter((id): id is string => !!id))
    ]
    const reasons: SlotRule[] = noCooking(date)
      ? [
          {
            rule: 'noCooking',
            mainCookingMinutes: null,
            sides: []
          }
        ]
      : []
    const time = results.find((r) => r.broken.time)?.broken.time
    if (time) {
      // About the day and not one recipe, so it names no side (#362).
      reasons.push({
        rule: time.rule,
        maxMinutes: time.maxMinutes
      })
    }
    const proteins = unique(
      results
        .filter((r) => r.broken.proteinGap)
        .map((r) => r.protein?.ingredientId)
    )
    if (proteins.length > 0) {
      reasons.push({
        rule: 'proteinGap',
        ingredientIds: proteins
      })
    }
    const families = unique(
      results
        .filter((r) => r.broken.proteinFamilyGap)
        .map((r) => r.protein?.familyId)
    )
    if (families.length > 0) {
      reasons.push({
        rule: 'proteinFamilyGap',
        proteinFamilyIds: families
      })
    }
    if (results.some((r) => r.broken.recipeGap)) {
      reasons.push({
        rule: 'recipeGap'
      })
    }
    return {
      reasons
    }
  }

  /** A recipe for the day, or why there is none. */
  const pick = (date: string): string | NoSuitableOption => {
    const special = eventsOn(date).find((e) => e.kind === 'special')
    const specialTag = special?.kind === 'special' ? special.tag : undefined
    const candidates = mains.filter(
      (recipe) =>
        recipe.id !== exclude.get(date) &&
        (!noCooking(date) || canHaveWithoutCooking(recipe, recipes)) &&
        (specialTag !== undefined
          ? recipe.specialTags.some((tag) => sameTag(tag, specialTag))
          : recipe.specialTags.length === 0)
    )
    const passing = candidates.filter((recipe) =>
      Object.values(broken(recipe, date)).every((breaks) => !breaks)
    )
    // A day without cooking after this one eats first (#342).
    const feeding = passing.filter((recipe) => feeds(recipe, date))
    const pool = feeding.length > 0 ? feeding : passing
    const recipe = pool[Math.floor(random() * pool.length)]
    if (!recipe) return reasonsFor(date, candidates, specialTag)
    planned.push({
      date,
      recipeId: recipe.id
    })
    return recipe.id
  }

  const servingsOn = (date: string) => {
    const more = eventsOn(date).find((e) => e.kind === 'moreServings')
    return more?.kind === 'moreServings'
      ? more.servings
      : settings.defaultServings
  }

  // Leftovers days the cooking days chose so far: date -> cooking day (#71).
  const pending = new Map<string, string>()
  /**
   * Whether a day can still eat a cooking day's leftovers (#71). One that has
   * them already (`eats`) keeps them with any event that doesn't decide what
   * it eats (#379).
   */
  const free = (date: string, from: string, eats = false) =>
    dates.includes(date) &&
    date > from &&
    daysBetween(from, date) <= FRIDGE_DAYS &&
    date >= todayDay &&
    (eats ? !decidingEvent(eventsOn(date)) : mayEatExtra(eventsOn(date))) &&
    typeof keep.get(date) !== 'string' &&
    !(
      typeof keep.get(date) === 'object' &&
      keep.get(date) &&
      'mealIds' in (keep.get(date) as object)
    ) &&
    !exclude.has(date) &&
    !pending.has(date)

  /** Whether an event takes its leftovers from the day. */
  const feedsEvent = (date: string) =>
    events.some(
      (e) =>
        e.kind === 'needLeftovers' &&
        e.source.from === 'day' &&
        e.source.date === date
    )

  /** Whether a day gets a new dinner here, and not the one it had. */
  const isNew = (date: string) => !keep.has(date) || placed === date

  /**
   * The day without cooking that would eat the recipe's leftovers, if it is
   * cooked on `date` (#342): one that is proposed too, or, when only this
   * day's dinner changes, one that had nothing to eat.
   */
  const feeds = (recipe: Recipe, date: string): string | undefined => {
    if (!recipe.leftoverFriendly || feedsEvent(date)) return undefined
    const changesOne = placed === date || exclude.has(date)
    return Array.from(
      {
        length: FRIDGE_DAYS
      },
      (_, index) => addDays(date, index + 1)
    ).find((day) => {
      const kept = keep.get(day)
      return (
        noCooking(day) &&
        free(day, date) &&
        // Not one that eats what another kept day cooks.
        ![
          ...extras
        ].some(
          ([from, { choice }]) =>
            from !== date &&
            !isNew(from) &&
            choice.use === 'day' &&
            choice.date === day
        ) &&
        (!keep.has(day) || (changesOne && !!kept)) &&
        leftoversWithoutCooking(recipe, recipes, undefined, sides.get(day))
      )
    })
  }

  /** The first day that the planner can make eat the recipe's leftovers. */
  const freeDayFor = (recipe: Recipe, date: string): string | undefined => {
    const kept = sides.get(date)
    return Array.from(
      {
        length: FRIDGE_DAYS
      },
      (_, index) => addDays(date, index + 1)
    ).find(
      (day) =>
        free(day, date) &&
        // A day emptied by hand is never taken.
        keep.get(day) !== null &&
        !noCooking(day) &&
        leftoversFit(
          recipe,
          recipes,
          timeLimitOn(day),
          kept?.recipeId === recipe.id ? kept.sides : undefined
        )
    )
  }

  // What the freezer has left for the days that get a new dinner here, one
  // after the other.
  let left: Stock | undefined
  const stockLeft = (): Stock => {
    left ??= stock?.() ?? []
    return left
  }
  const tolerance = settings.packTolerancePercent

  /** What leftovers days of events eat from a day. */
  const eatenByEvents = (date: string) =>
    events.reduce(
      (sum, e) =>
        e.kind === 'needLeftovers' &&
        e.source.from === 'day' &&
        e.source.date === date &&
        dates.includes(e.date)
          ? sum + servingsOn(e.date)
          : sum,
      0
    )

  /**
   * Where a cooking day's extra servings go (#71): null unless its recipe
   * is leftover friendly (or it kept a choice, which a swap can give to a
   * dinner that isn't) and no Rester condition takes from it. A kept choice
   * stays while it can; one that can't becomes none.
   */
  const extraFor = (date: string, recipeId: string): PlanExtra | null => {
    const recipe = recipes.find((r) => r.id === recipeId)
    const feedsCondition = feedsEvent(date)
    const kept = extras.get(date)
    const keptHere =
      kept && kept.recipeId === recipeId ? kept.choice : undefined
    if (feedsCondition || (!recipe?.leftoverFriendly && !keptHere)) return null
    let choice: PlanDayExtra
    const eater =
      recipe && !keptHere && isNew(date) ? feeds(recipe, date) : undefined
    if (eater) {
      // Whatever "Laga dubbelt av restvänliga recept" says (#342).
      choice = {
        use: 'day',
        date: eater
      }
    } else if (keptHere) {
      choice = keptHere
      if (
        (choice.use === 'day' && !free(choice.date, date, true)) ||
        (choice.use === 'freezer' && !recipe?.freezable)
      ) {
        choice = {
          use: 'none'
        }
      }
    } else if (!settings.alwaysMakeLeftovers) {
      choice = {
        use: 'none'
      }
    } else if (recipe?.freezable) {
      choice = {
        use: 'freezer'
      }
    } else {
      const next = recipe && freeDayFor(recipe, date)
      choice = next
        ? {
            use: 'day',
            date: next
          }
        : {
            use: 'none'
          }
    }
    const own = servingsOn(date)
    const proposed: PlanExtra = {
      use: choice.use,
      servings:
        choice.use === 'none'
          ? 0
          : ((keptHere && kept?.servings) ??
            (choice.use === 'day'
              ? servingsOn(choice.date)
              : Math.min(own, MEAL_MAX))),
      date: choice.use === 'day' ? choice.date : null
    }
    // Only a new dinner's extra follows the pack (#411).
    const extra =
      recipe && !keptHere && isNew(date)
        ? settleExtra({
            own,
            proposed,
            needed: eater ? proposed.servings : 0,
            freeDay: freeDayFor(recipe, date),
            freezable: recipe.freezable,
            packGives: (servings) =>
              packServings(
                recipe,
                servings,
                stockLeft(),
                ingredients,
                tolerance
              )
          })
        : proposed
    if (extra.use === 'day' && extra.date) pending.set(extra.date, date)
    return extra
  }

  /** The extra of a day's dinner, whose packs a new one takes. */
  const placeExtra = (date: string, recipeId: string): PlanExtra | null => {
    const extra = extraFor(date, recipeId)
    const recipe = recipes.find((r) => r.id === recipeId)
    if (recipe && isNew(date)) {
      claimPacks(
        recipe,
        servingsOn(date) + eatenByEvents(date) + (extra?.servings ?? 0),
        stockLeft(),
        ingredients,
        tolerance
      )
    }
    return extra
  }

  // Ready-made meals as a fallback (#240): boxes a Rester condition has
  // reserved, boxes the plan will freeze and boxes another day took are not
  // free.
  const taken = new Set(
    events.flatMap((e) =>
      e.kind === 'needLeftovers' && e.source.from === 'freezer'
        ? e.source.mealIds
        : []
    )
  )
  const boxFree = (meal: FreezerMeal) =>
    !meal.plannedFrom && !taken.has(meal.id)
  const portion = (meal: FreezerMeal) => ({
    mealId: meal.id,
    recipeId: meal.recipeId,
    recipeName: recipes.find((r) => r.id === meal.recipeId)?.name ?? '',
    servings: meal.servings
  })
  /** A day's boxes of one recipe that cover its servings, or none. */
  const boxesFor = (
    servings: number,
    not?: string,
    allowed: (recipeId: string) => boolean = () => true
  ): FreezerMeal[] | undefined =>
    coveringBoxes(
      meals.filter(
        (m) => boxFree(m) && m.recipeId !== not && allowed(m.recipeId)
      ),
      servings
    )
  const freezerDay = (date: string, boxes: FreezerMeal[]) => {
    const fromFreezer = boxes.map(portion)
    for (const meal of boxes) taken.add(meal.id)
    return {
      date,
      dinner: {
        recipeId: fromFreezer[0].recipeId,
        recipeName: fromFreezer[0].recipeName,
        servings: fromFreezer.reduce((sum, m) => sum + m.servings, 0),
        leftoversOf: null,
        fromFreezer,
        packs: [],
        sides: [],
        extra: null
      },
      noSuitableOption: null
    }
  }

  /** Whether a day can eat ready-made meals of the recipe (#342). */
  const readyOn = (date: string) => (recipeId: string) => {
    if (!noCooking(date)) return true
    const recipe = mains.find((r) => r.id === recipeId)
    const had = sides.get(date)
    return (
      !!recipe &&
      recipe.specialTags.length === 0 &&
      sidesWithoutCooking(
        recipe,
        had?.source === 'freezer' && had.recipeId === recipeId
          ? had.sides
          : recipe.sides,
        recipes
      )
    )
  }

  const days: Omit<PlanDay, 'brokenRules'>[] = []
  /**
   * The nearest day before that keeps its dinner and can be cooked bigger for
   * this day without cooking (#342). An extra in the freezer doesn't stop it,
   * unless a day has reserved its box.
   */
  const feederOf = (date: string) =>
    [
      ...days
    ]
      .reverse()
      .find(({ date: from, dinner }) => {
        const recipe = recipes.find((r) => r.id === dinner?.recipeId)
        return (
          recipe?.leftoverFriendly &&
          from >= todayDay &&
          !dinner?.leftoversOf &&
          dinner?.fromFreezer.length === 0 &&
          !notFrom.has(from) &&
          free(date, from) &&
          !feedsEvent(from) &&
          ![
            ...pending.values()
          ].includes(from) &&
          !taken.has(plannedMealId(from)) &&
          leftoversWithoutCooking(
            recipe,
            recipes,
            sides.get(from)?.recipeId === recipe.id
              ? sides.get(from)?.sides
              : undefined,
            sides.get(date)
          )
        )
      })
  for (const date of dates) {
    if (has(date, 'noDinner')) {
      days.push({
        date,
        dinner: null,
        noSuitableOption: null
      })
      continue
    }
    const leftovers = eventsOn(date).find((e) => e.kind === 'needLeftovers')
    if (leftovers?.kind === 'needLeftovers') {
      const { source } = leftovers
      if (source.from === 'freezer') {
        const fromFreezer = source.mealIds.flatMap((id) => {
          const meal = meals.find((m) => m.id === id)
          return meal
            ? [
                {
                  mealId: meal.id,
                  recipeId: meal.recipeId,
                  recipeName:
                    recipes.find((r) => r.id === meal.recipeId)?.name ?? '',
                  servings: meal.servings
                }
              ]
            : []
        })
        days.push({
          date,
          dinner: fromFreezer[0]
            ? {
                recipeId: fromFreezer[0].recipeId,
                recipeName: fromFreezer[0].recipeName,
                servings: fromFreezer.reduce((sum, m) => sum + m.servings, 0),
                leftoversOf: null,
                fromFreezer,
                packs: [],
                sides: [],
                extra: null
              }
            : null,
          noSuitableOption: null
        })
        continue
      }
      const cooked = [
        ...days,
        ...outside.filter((d) => !dates.includes(d.date))
      ].find((d) => d.date === source.date)?.dinner
      days.push({
        date,
        dinner:
          cooked && !cooked.leftoversOf && cooked.fromFreezer.length === 0
            ? {
                recipeId: cooked.recipeId,
                recipeName: cooked.recipeName,
                servings: servingsOn(date),
                leftoversOf: source.date,
                fromFreezer: [],
                packs: [],
                sides: [],
                extra: null
              }
            : null,
        noSuitableOption: null
      })
      continue
    }
    if (noCooking(date) && !keep.has(date) && !pending.has(date)) {
      const feeder = feederOf(date)
      if (feeder?.dinner) {
        pending.set(date, feeder.date)
        feeder.dinner.extra = {
          use: 'day',
          servings: servingsOn(date),
          date
        }
      }
    }
    // A day that eats a cooking day's extra servings (#71).
    const from = pending.get(date)
    const cookedThere = days.find((d) => d.date === from)?.dinner
    if (from && cookedThere) {
      days.push({
        date,
        dinner: {
          recipeId: cookedThere.recipeId,
          recipeName: cookedThere.recipeName,
          servings: cookedThere.extra?.servings ?? servingsOn(date),
          leftoversOf: from,
          fromFreezer: [],
          packs: [],
          sides: [],
          extra: null
        },
        noSuitableOption: null
      })
      continue
    }
    // The boxes the planner chose before stay while they are still free.
    const kept = keep.get(date)
    if (kept && typeof kept === 'object' && 'mealIds' in kept) {
      const boxes = kept.mealIds.flatMap((id) => {
        const meal = meals.find((m) => m.id === id)
        return meal && boxFree(meal)
          ? [
              meal
            ]
          : []
      })
      if (boxes.length > 0 && boxes.length === kept.mealIds.length) {
        days.push(freezerDay(date, boxes))
        continue
      }
    }
    const keptDay =
      kept && typeof kept === 'object' && 'mealIds' in kept ? undefined : kept
    const wanted = keep.has(date) && keptDay !== undefined
    // A day without cooking gets ready-made meals before a recipe (#342).
    if (noCooking(date) && !wanted && !exclude.has(date)) {
      const boxes = boxesFor(servingsOn(date), undefined, readyOn(date))
      if (boxes) {
        days.push(freezerDay(date, boxes))
        continue
      }
    }
    const picked = wanted ? (keptDay ?? null) : pick(date)
    // No recipe fits: ready-made meals that cover the day's servings, but
    // never on a re-rolled day (#240).
    if (
      typeof picked !== 'string' &&
      !wanted &&
      (!exclude.has(date) || refreeze.has(date))
    ) {
      const boxes = boxesFor(servingsOn(date), exclude.get(date), readyOn(date))
      if (boxes) {
        days.push(freezerDay(date, boxes))
        continue
      }
    }
    days.push({
      date,
      dinner:
        typeof picked === 'string'
          ? {
              recipeId: picked,
              recipeName: recipes.find((r) => r.id === picked)?.name ?? '',
              servings: servingsOn(date),
              leftoversOf: null,
              fromFreezer: [],
              packs: [],
              sides: [],
              extra: placeExtra(date, picked)
            }
          : null,
      noSuitableOption: typeof picked === 'string' ? null : picked
    })
  }
  // A cooking day is cooked bigger by what goes to the freezer, and by the
  // servings of its leftovers days (#71).
  for (const day of days) {
    const extra = day.dinner?.extra
    if (day.dinner && extra?.use === 'freezer') {
      day.dinner.servings += extra.servings
    }
  }
  for (const day of days) {
    if (day.dinner?.leftoversOf) {
      const cooked = days.find((d) => d.date === day.dinner?.leftoversOf)
      if (cooked?.dinner) {
        cooked.dinner.servings += day.dinner.servings
      }
    }
  }
  serveSides(days, {
    recipes,
    kept: sides,
    random,
    limitOn: (date) => (noCooking(date) ? 0 : timeLimitOn(date)),
    noCooking,
    plannerChose: (date) => !has(date, 'needLeftovers'),
    outside
  })

  // The rules each cooking day's dinner breaks (#67), for the time with the
  // sides it has (#362). Leftovers and freezer days can break only the time
  // rule, with a side they make themselves (#341).
  const sideTimeRule = ({
    date,
    dinner
  }: (typeof days)[number]): CandidateRule[] => {
    const rule = timeRule(date, 0, dinner?.sides ?? [])
    return rule
      ? [
          rule
        ]
      : []
  }
  // On a day without cooking: what it makes that needs cooking (#342).
  const noCookingRule = (
    { date, dinner }: (typeof days)[number],
    main?: Recipe
  ): CandidateRule[] => {
    if (!dinner || !noCooking(date)) return []
    const made = cookedSides(dinner, recipes)
    const mainCookingMinutes = main?.cookingMinutes || null
    return mainCookingMinutes || made.length > 0
      ? [
          {
            rule: 'noCooking',
            mainCookingMinutes,
            sides: made
          }
        ]
      : []
  }
  return days.map((day) => {
    const recipe = recipes.find((r) => r.id === day.dinner?.recipeId)
    const cooks =
      recipe && !day.dinner?.leftoversOf && !day.dinner?.fromFreezer.length
    return {
      ...day,
      brokenRules: cooks
        ? [
            ...noCookingRule(day, recipe),
            ...rulesFor(recipe, day.date, checker, events, day.dinner?.sides)
          ]
        : [
            ...noCookingRule(day),
            ...sideTimeRule(day)
          ]
    }
  })
}

/**
 * The rules a recipe breaks on a day, in the order of `CandidateRule`:
 * the slot-emptying rules, with a gap naming the recipe's own protein or
 * family, and the special rule either way round. Shared by the empty-slot
 * picker (#65) and each day's broken rules (#67).
 */
function rulesFor(
  recipe: Recipe,
  date: string,
  { proteinOf, broken }: ReturnType<typeof ruleChecker>,
  events: PlanEvent[],
  /** The sides the day has, when it already has the recipe (#362). */
  made?: readonly DaySide[]
): CandidateRule[] {
  const special = events.find((e) => e.date === date && e.kind === 'special')
  const specialTag = special?.kind === 'special' ? special.tag : undefined
  const breaks = broken(recipe, date, made)
  const main = proteinOf.get(recipe.id)
  const rules: CandidateRule[] = []
  if (breaks.time) rules.push(breaks.time)
  if (
    specialTag !== undefined &&
    !recipe.specialTags.some((tag) => sameTag(tag, specialTag))
  ) {
    rules.push({
      rule: 'missingTag',
      tag: specialTag
    })
  }
  if (specialTag === undefined && recipe.specialTags.length > 0) {
    rules.push({
      rule: 'specialRecipe',
      tags: recipe.specialTags
    })
  }
  if (breaks.proteinGap && main) {
    rules.push({
      rule: 'proteinGap',
      ingredientIds: [
        main.ingredientId
      ]
    })
  }
  if (breaks.proteinFamilyGap && main?.familyId) {
    rules.push({
      rule: 'proteinFamilyGap',
      proteinFamilyIds: [
        main.familyId
      ]
    })
  }
  if (breaks.recipeGap) {
    rules.push({
      rule: 'recipeGap'
    })
  }
  return rules
}

/**
 * Each day's dinner or empty-day flag, for keeping a plan as it is. A
 * leftovers day isn't kept: its cooking day's extra (#71) or its Rester
 * condition makes it again. A no-dinner day is worked out from its events.
 */
function keepAll(plan: Plan): Map<string, KeptDay> {
  return new Map(
    plan.days.flatMap(
      (
        day
      ): [
        string,
        KeptDay
      ][] =>
        day.dinner?.leftoversOf
          ? []
          : [
              [
                day.date,
                day.dinner?.fromFreezer.length
                  ? {
                      mealIds: day.dinner.fromFreezer.map((p) => p.mealId)
                    }
                  : (day.dinner?.recipeId ?? day.noSuitableOption)
              ]
            ]
    )
  )
}

/** Each cooking day's choice for its extra servings, to keep it (#71). */
function keepExtras(plan: Plan): Map<string, KeptExtra> {
  return new Map(
    plan.days.flatMap(
      (
        day
      ): [
        string,
        KeptExtra
      ][] => {
        const extra = day.dinner?.extra
        if (!day.dinner || !extra) return []
        const eater = extra.date
        return [
          [
            day.date,
            {
              recipeId: day.dinner.recipeId,
              ...(extra.use === 'freezer' || (extra.use === 'day' && eater)
                ? {
                    servings: extra.servings
                  }
                : {}),
              choice:
                extra.use === 'day' && eater
                  ? {
                      use: 'day',
                      date: eater
                    }
                  : {
                      use: extra.use === 'day' ? 'none' : extra.use
                    }
            }
          ]
        ]
      }
    )
  )
}

/** The events on `date`. */
function eventsOnDate(date: string, events: PlanEvent[]): PlanEvent[] {
  return events.filter((e) => e.date === date)
}

/**
 * The kind of `date`'s day in the plan (#315), from the day's dinner and
 * events; a date without a day counts as empty.
 */
function kindOn(plan: Plan, date: string, events: PlanEvent[]): DayKind {
  return dayKind(
    plan.days.find((d) => d.date === date)?.dinner,
    eventsOnDate(date, events)
  )
}

/** The id of the box a day's dinner will freeze (#71). */
export function plannedMealId(date: string): string {
  return `meal-planned-${date}`
}

type CandidateOptions = {
  recipes: Recipe[]
  settings: HouseholdSettings
  /** Days planned before the plan, for the gaps. */
  earlier: PlanDay[]
  events?: PlanEvent[]
  ingredients?: Ingredient[]
  /**
   * A main protein ingredient's id, `none` for recipes without one, or
   * `unclaimed` for recipes whose main protein has an unclaimed pack (#69).
   */
  protein?: string
  /** The freezer's stock that the plans' other days haven't claimed (#69). */
  stock?: Stock
  /**
   * The servings the day would be cooked at with a recipe, once its extra has
   * followed the pack (#411), for how much of the stock it needs. Defaults to
   * the household's `defaultServings`.
   */
  servingsWith?: (recipe: Recipe) => number
}

const collator = new Intl.Collator('sv')

/** The id of the hand-added days when they claim packs as one plan. */
const HAND_PLAN_ID = 'hand'

/**
 * Every main recipe for a day of the plan with the rules it would break
 * there, fewest first, then the best freezer coverage (#69), then A–Ö
 * (#65). A day without cooking lists only what it can have (#342). The gaps count the plan's other cooked dinners and the earlier
 * days; leftovers days don't count.
 */
export function rankCandidates(
  days: PlanDay[],
  date: string,
  {
    recipes,
    settings,
    earlier,
    events = [],
    ingredients = [],
    protein,
    stock = [],
    servingsWith = () => settings.defaultServings
  }: CandidateOptions
): SlotCandidate[] {
  const planned: Planned[] = [
    ...earlier,
    ...days
  ].flatMap((day) =>
    day.date !== date &&
    day.dinner?.recipeId &&
    !day.dinner.leftoversOf &&
    day.dinner.fromFreezer.length === 0
      ? [
          {
            date: day.date,
            recipeId: day.dinner.recipeId
          }
        ]
      : []
  )
  const checker = ruleChecker({
    recipes,
    settings,
    events,
    ingredients,
    planned
  })

  const noCooking = hasNoCooking(eventsOnDate(date, events))
  return recipes
    .filter(
      (recipe) =>
        !recipe.isSide && (!noCooking || canHaveWithoutCooking(recipe, recipes))
    )
    .map((recipe) => ({
      recipe,
      rules: rulesFor(recipe, date, checker, events),
      ...coverageOf(
        recipe,
        servingsWith(recipe),
        stock,
        ingredients,
        settings.packTolerancePercent
      )
    }))
    .filter(({ recipe, packs }) => {
      if (protein === undefined) return true
      const main = checker.proteinOf.get(recipe.id)
      if (protein === 'unclaimed') {
        return packs.some((pack) => pack.ingredientId === main?.ingredientId)
      }
      return protein === 'none' ? !main : main?.ingredientId === protein
    })
    .sort(
      (a, b) =>
        a.rules.length - b.rules.length ||
        COVERAGE_RANK[a.coverage] - COVERAGE_RANK[b.coverage] ||
        collator.compare(a.recipe.name, b.recipe.name)
    )
    .map(({ recipe, rules, coverage, packs }) => ({
      recipeId: recipe.id,
      brokenRules: rules,
      coverage,
      packs
    }))
}

type PlanMockOptions = {
  /** The recipe mock's current recipes. */
  recipes: () => Recipe[]
  settings?: () => HouseholdSettings
  /** The event mock's current events (#61). */
  events?: () => PlanEvent[]
  /** The freezer's current ready-made meals, for leftovers from it. */
  meals?: () => FreezerMeal[]
  /** The ingredients' current list, for the protein gaps (#63). */
  ingredients?: () => Ingredient[]
  /** The freezer's current packs, assigned to the dinners (#69). */
  packs?: () => FreezerPack[]
  /**
   * Called with the ids of planned boxes a plan edit dropped, so the events
   * that reserved them lose them (#254).
   */
  onBoxesDropped?: (ids: string[]) => void
  /** Plans to start with, e.g. in tests. */
  plans?: CurrentPlans
  /** The plan before the current ones, which the gaps look back into. */
  previous?: Plan | null
}

/**
 * Answers the plan requests from memory. Returns undefined for any other
 * request, so the caller can pass it on.
 */
export function createPlanMockHandler({
  recipes,
  settings = readMockSettings,
  events = () => [],
  meals = () => [],
  ingredients = () => [],
  packs = () => [],
  onBoxesDropped = () => {},
  plans = {
    active: null,
    draft: null
  },
  previous = null
}: PlanMockOptions) {
  let { active, draft } = plans
  // The dinners added by hand to days outside the confirmed plan (#135,
  // #136), by date. They are no plan; the frontend sees them as plan days.
  const handDays = new Map<string, PlanDay>()
  // What a draft started with (#135): the hand-added days it copied, and how
  // each of its days looked then, to tell an edited copy from an untouched
  // one when it is confirmed.
  let copied = new Set<string>()
  let proposed = new Map<string, string>()
  const signature = (day: PlanDay | undefined) =>
    JSON.stringify([
      day?.dinner?.recipeId ?? null,
      day?.dinner?.leftoversOf ?? null,
      day?.dinner?.fromFreezer?.length ?? 0,
      day?.dinner?.sides.map((side) => [
        sideKey(side),
        side.leftovers
      ]) ?? [],
      day?.dinner?.extra?.use ?? null,
      day?.dinner?.extra?.date ?? null,
      day?.noSuitableOption ?? null
    ])
  const snapshot = (plan: Plan, copies: Set<string>) => {
    copied = copies
    proposed = new Map(
      plan.days.map((day) => [
        day.date,
        signature(day)
      ])
    )
  }
  /** A hand-added dinner or a copy of one: its extra is always none. */
  const withoutExtra = (days: PlanDay[], dates: Set<string>): PlanDay[] =>
    days.map((day) => {
      const recipe = recipes().find((r) => r.id === day.dinner?.recipeId)
      if (!day.dinner || !dates.has(day.date) || day.dinner.fromFreezer.length)
        return day
      return {
        ...day,
        dinner: {
          ...day.dinner,
          // A day without cooking eats from it (#342).
          extra:
            day.dinner.extra?.use === 'day'
              ? day.dinner.extra
              : recipe?.leftoverFriendly
                ? {
                    use: 'none',
                    servings: 0,
                    date: null
                  }
                : null
        }
      }
    })

  /** The other plans' days before `plan` starts, for the gaps. */
  const earlierThan = (
    plan: PlanPeriod & {
      id?: string
    }
  ): PlanDay[] =>
    [
      previous,
      active
    ]
      .flatMap((other) =>
        other && other.id !== plan.id
          ? other.days.filter((day) => day.date < plan.firstDay)
          : []
      )
      // The dinners added by hand before the period count for the gaps too.
      .concat(
        [
          ...handDays.values()
        ].filter((day) => day.date < plan.firstDay)
      )

  /**
   * The days before `plan` that its leftovers days can eat from (#341): the
   * active plan's, for a draft, and the dinners added by hand.
   */
  const outsideOf = (
    plan: PlanPeriod & {
      id?: string
    }
  ): PlanDay[] =>
    [
      ...(active && active.id !== plan.id ? active.days : []),
      ...handDays.values()
    ].filter((day) => day.date < plan.firstDay)

  const generate = (
    plan: PlanPeriod & {
      id?: string
    },
    keep?: Map<string, KeptDay>,
    exclude?: Map<string, string>,
    sides?: Map<string, KeptSide>,
    // A stored plan keeps its extra servings' choices (#71).
    extras: Map<string, KeptExtra> | undefined = 'days' in plan
      ? keepExtras(plan as Plan)
      : undefined,
    refreeze?: Set<string>,
    changed: {
      placed?: string
      notFrom?: Set<string>
    } = {}
  ) =>
    generateDays(plan, {
      ...changed,
      recipes: recipes(),
      settings: settings(),
      earlier: earlierThan(plan),
      events: events(),
      meals: meals(),
      ingredients: ingredients(),
      keep,
      exclude,
      refreeze,
      sides,
      extras,
      outside: outsideOf(plan),
      stock: () =>
        stockWithout(
          plan.id,
          (day) =>
            day.date === changed.placed ||
            (!keep?.has(day.date) && !day.dinner?.leftoversOf)
        ),
      today: today()
    })

  /**
   * The stock that the plans leave when the `replaced` days of one of them
   * claim nothing. A plan without an id is a new draft, which replaces the old
   * one. Reads the plans as they are stored, so generating one can ask for it.
   */
  const stockWithout = (
    planId: string | undefined,
    replaced: (day: PlanDay) => boolean
  ): Stock => {
    const stock = stockOf(packs())
    const hand = [
      ...handDays.values()
    ].map((day) => cookedFor(day, active?.days ?? [], recipes()))
    assignPacks<Plan>(
      [
        active,
        handPlan(hand),
        planId === undefined ? null : draft
      ]
        .filter((plan): plan is Plan => plan !== null)
        .map((plan) =>
          plan.id === planId
            ? {
                ...plan,
                days: plan.days.map((day) =>
                  replaced(day)
                    ? {
                        ...day,
                        dinner: null
                      }
                    : day
                )
              }
            : plan
        ),
      stock,
      assignable()
    )
    return stock
  }

  const assignable = () => ({
    recipes: recipes(),
    ingredients: ingredients(),
    today: today(),
    tolerance: settings().packTolerancePercent
  })

  /**
   * Proposes the given days again in a plan. Every other day keeps what
   * `keep` and `sides` say, and its extra. The days that `refed` lists feed
   * a leftovers day whose own servings changed, which it eats now.
   */
  const repropose = <P extends Plan>(
    plan: P,
    dates: string[],
    keep: Map<string, KeptDay>,
    sides: Map<string, KeptSide>,
    refed: string[] = []
  ): P => {
    const extras = keepExtras(plan)
    for (const date of refed) {
      const kept = extras.get(date)
      if (kept) {
        extras.set(date, {
          ...kept,
          servings: undefined
        })
      }
    }
    // A day that fed an event has no extra, and gets none when that ends.
    for (const { date, dinner } of plan.days) {
      const recipe = recipes().find((r) => r.id === dinner?.recipeId)
      if (
        dinner &&
        !dinner.extra &&
        !dinner.leftoversOf &&
        !dinner.fromFreezer.length &&
        recipe?.leftoverFriendly
      ) {
        extras.set(date, {
          recipeId: recipe.id,
          choice: {
            use: 'none'
          }
        })
      }
    }
    for (const date of dates) {
      keep.delete(date)
      // A day proposed again loses its extra.
      extras.delete(date)
      const kept = sides.get(date)
      if (kept && hasNoCooking(eventsOnDate(date, events()))) {
        sides.set(date, keptWithoutCooking(kept, recipes()))
      }
    }
    // The day that cooked for one of them no longer does.
    for (const [date, kept] of extras) {
      if (kept.choice.use === 'day' && dates.includes(kept.choice.date)) {
        extras.set(date, {
          ...kept,
          choice: {
            use: 'none'
          }
        })
      }
    }
    return {
      ...plan,
      days: generate(plan, keep, undefined, sides, extras)
    }
  }

  /**
   * Days emptied by hand that an event decides for now, by plan status: they
   * are empty again when it goes (#379). Without such an event the day itself
   * shows it, with no dinner and no flag.
   */
  const emptied = {
    active: new Set<string>(),
    draft: new Set<string>()
  }

  /**
   * The boxes a planner's freezer day has when it needs `servings`: its own
   * while they cover them with none to spare, else others of the same recipe.
   */
  const boxesOn = (
    plan: Plan,
    day: PlanDay,
    servings: number
  ): string[] | undefined => {
    const has = day.dinner?.fromFreezer ?? []
    const total = has.reduce((sum, box) => sum + box.servings, 0)
    if (
      total >= servings &&
      has.every((box) => total - box.servings < servings)
    ) {
      return has.map((box) => box.mealId)
    }
    const taken = new Set(
      [
        active,
        draft
      ].flatMap((other) =>
        (other?.days ?? [])
          .filter((d) => other?.id !== plan.id || d.date !== day.date)
          .flatMap((d) => d.dinner?.fromFreezer.map((box) => box.mealId) ?? [])
      )
    )
    for (const event of events()) {
      if (event.kind === 'needLeftovers' && event.source.from === 'freezer') {
        for (const id of event.source.mealIds) taken.add(id)
      }
    }
    return coveringBoxes(
      meals().filter(
        (meal) =>
          meal.recipeId === day.dinner?.recipeId &&
          !meal.plannedFrom &&
          !taken.has(meal.id)
      ),
      servings
    )?.map((meal) => meal.id)
  }

  /**
   * The plan after the events on `dates` changed from `before` (#379), and
   * the days that had to be proposed again. A day keeps what it eats unless an
   * event decides it or did, it has nothing to keep, or its dinner stops
   * fitting. A day emptied by hand stays empty.
   */
  const follow = <P extends Plan>(
    plan: P,
    dates: string[],
    before: PlanEvent[]
  ): {
    plan: P
    again: string[]
  } => {
    const keep = keepAll(plan)
    const sides = keepSides(plan)
    const wasEmptied = emptied[plan.status]
    const again: string[] = []
    const refed: string[] = []
    for (const day of plan.days) {
      const { date, dinner } = day
      if (!dates.includes(date)) continue
      const had = eventsOnDate(date, before)
      const has = eventsOnDate(date, events())
      if (!decidingEvent(had) && !dinner && !day.noSuitableOption) {
        wasEmptied.add(date)
      }
      if (decidingEvent(has)) {
        again.push(date)
        continue
      }
      if (wasEmptied.delete(date)) {
        keep.set(date, null)
        sides.delete(date)
        continue
      }
      const recipe = recipes().find((r) => r.id === dinner?.recipeId)
      const daySides = sides.get(date)
      if (decidingEvent(had) || !dinner || !recipe || !daySides) {
        again.push(date)
        continue
      }
      const rulesBefore = dayRules(date, had, settings())
      const rules = dayRules(date, has, settings())
      if (dinner.leftoversOf && rules.servings !== rulesBefore.servings) {
        refed.push(dinner.leftoversOf)
      }
      const kept = keptDinner(recipe, daySides, rulesBefore, rules, recipes())
      const boxes =
        dinner.fromFreezer.length && rules.servings !== rulesBefore.servings
          ? boxesOn(plan, day, rules.servings)
          : dinner.fromFreezer.map((box) => box.mealId)
      if (!kept || !boxes) {
        again.push(date)
        continue
      }
      if (boxes.length > 0) {
        keep.set(date, {
          mealIds: boxes
        })
      }
      // A draft's untouched copy of a hand-added dinner stays what that is.
      const hand =
        plan.status === 'draft' && copied.has(date)
          ? handDays.get(date)
          : undefined
      sides.set(
        date,
        (hand?.dinner?.recipeId === recipe.id &&
          signature(day) === proposed.get(date) &&
          keepSides({
            days: [
              hand
            ]
          }).get(date)) ||
          kept
      )
    }
    const next = repropose(plan, again, keep, sides, refed)
    if (plan.status === 'draft') {
      // An event that keeps the dinner is no edit of the draft's day.
      for (const day of plan.days) {
        if (
          dates.includes(day.date) &&
          !again.includes(day.date) &&
          signature(day) === proposed.get(day.date)
        ) {
          proposed.set(
            day.date,
            signature(next.days.find((d) => d.date === day.date))
          )
        }
      }
    }
    return {
      plan: next,
      again
    }
  }

  /** A day outside the plan with this dinner, added by hand (#135). */
  const handDay = (date: string, recipeId: string, sides?: KeptSide): PlanDay =>
    withoutExtra(
      generate(
        {
          id: HAND_PLAN_ID,
          firstDay: date,
          lastDay: date
        },
        new Map([
          [
            date,
            recipeId
          ]
        ]),
        undefined,
        sides &&
          new Map([
            [
              date,
              sides
            ]
          ]),
        new Map<string, KeptExtra>([
          [
            date,
            {
              recipeId,
              choice: {
                use: 'none'
              }
            }
          ]
        ])
      ),
      new Set([
        date
      ])
    )[0]

  /**
   * Hand-added days whose events changed (#342): on a day without cooking a
   * main that needs cooking is taken away, and the rest stays, flagged for a
   * side that needs it.
   */
  const settleHandDays = (dates: string[]) => {
    for (const date of dates) {
      const day = handDays.get(date)
      const recipe = recipes().find((r) => r.id === day?.dinner?.recipeId)
      const dayEvents = eventsOnDate(date, events())
      if (!day || !recipe || date < today() || decidingEvent(dayEvents)) {
        continue
      }
      const without = hasNoCooking(dayEvents)
      if (without && recipe.cookingMinutes > 0) {
        handDays.delete(date)
        continue
      }
      const kept = keepSides({
        days: [
          day
        ]
      }).get(date)
      handDays.set(
        date,
        handDay(
          date,
          recipe.id,
          kept && without ? keptWithoutCooking(kept, recipes()) : kept
        )
      )
    }
  }

  /** The answer when a day without cooking can't have the recipe (#342). */
  const refusesCooking = (
    date: string,
    recipe: Recipe | undefined,
    sides?: SideRef[]
  ): Response | undefined =>
    recipe &&
    hasNoCooking(eventsOnDate(date, events())) &&
    !canHaveWithoutCooking(recipe, recipes(), sides)
      ? problem(
          422,
          'Unprocessable Entity',
          `${recipe.name} can't be placed on ${date}: it needs cooking, and the day has a no cooking event.`,
          ProblemCode.NEEDS_COOKING
        )
      : undefined

  /**
   * The plan as it stands, with each day's broken rules worked out again:
   * a recipe, a setting or another day may have changed since (#67).
   */
  const current = <P extends Plan>(plan: P | null): P | null =>
    plan && {
      ...plan,
      days: generate(plan, keepAll(plan), undefined, keepSides(plan))
    }

  /**
   * The hand-added days as they are shown: cooked bigger for the active
   * plan's leftovers days that eat from them (#341).
   */
  const handNow = (): PlanDay[] => {
    const eating = current(active)?.days ?? []
    return [
      ...handDays.values()
    ].map((day) => cookedFor(day, eating, recipes()))
  }

  /** The hand-added days as one plan, so they claim packs too (#135). */
  const handPlan = (days = handNow()): Plan => ({
    id: HAND_PLAN_ID,
    status: 'active',
    firstDay: today(),
    lastDay: today(),
    keepLaterDinners: null,
    keepHandAddedDinners: null,
    days: days.sort((a, b) => a.date.localeCompare(b.date))
  })

  /**
   * The plans with each dinner's packs (#69): the active plan claims first,
   * then the hand-added days (#135), then the draft from what's left. Uses
   * the stock up.
   */
  const withPacks = <P extends Plan>(
    list: (P | null)[],
    stock: Stock = stockOf(packs())
  ): (P | null)[] => {
    const plans = list.filter((plan): plan is P => plan !== null)
    const assigned = assignPacks<Plan>(
      [
        ...plans.filter((plan) => plan.status !== 'draft'),
        handPlan(),
        ...plans.filter((plan) => plan.status === 'draft')
      ],
      stock,
      assignable()
    )
    return list.map(
      (plan) => plan && ((assigned.find((a) => a.id === plan.id) as P) ?? plan)
    )
  }

  /** The hand-added days with the packs they hold, after the active plan's. */
  const handWithPacks = (): PlanDay[] => {
    const assigned = assignPacks<Plan>(
      [
        ...(active
          ? [
              current(active) as Plan
            ]
          : []),
        handPlan()
      ],
      stockOf(packs()),
      assignable()
    )
    return assigned[assigned.length - 1].days as PlanDay[]
  }

  /** A plan just edited, with its packs, as the edit requests answer. */
  const presented = (plan: Plan): Plan => {
    const [activeNow, draftNow] = withPacks<Plan>([
      current(active),
      current(draft)
    ])
    return (
      [
        activeNow,
        draftNow
      ].find((p) => p?.id === plan.id) ?? plan
    )
  }

  /** Stores an edited plan as the draft or the active plan. */
  const save = (plan: Plan): Plan => {
    if (plan.status === 'draft') {
      draft = plan
    } else active = plan
    return plan
  }

  /**
   * The boxes the plans will freeze (#71): one per dinner whose extra
   * servings go to the freezer. Where the draft overlaps the active plan,
   * the draft's day counts, as it replaces the active one on confirming.
   */
  const plannedMealsOf = (): FreezerMeal[] => {
    const byDate = new Map<string, FreezerMeal>()
    for (const plan of [
      active,
      draft
    ]) {
      for (const day of plan?.days ?? []) {
        if (day.dinner?.extra?.use !== 'freezer' || !day.dinner.recipeId) {
          if (plan === draft) byDate.delete(day.date)
          continue
        }
        byDate.set(day.date, {
          id: plannedMealId(day.date),
          recipeId: day.dinner.recipeId,
          servings: day.dinner.extra.servings,
          addedOn: day.date,
          plannedFor: null,
          plannedFrom: day.date
        })
      }
    }
    return [
      ...byDate.values()
    ]
  }

  /**
   * Stores an edited plan and answers with it. Planned boxes the edit
   * dropped (a re-roll, a swap, a new recipe, the extra going elsewhere)
   * leave the events that reserved them, which re-plan their days (#254).
   * A swap names the dates whose boxes are made anew, with new ids. The
   * mock doesn't work out what a change leaves of the shopping (#80), so
   * `unusedBought` is always null.
   */
  const commit = (plan: Plan, remade: string[] = []): PlanWithUnusedBought => {
    const before = plannedMealsOf().map((m) => m.id)
    save(plan)
    const after = plannedMealsOf().map((m) => m.id)
    const dropped = [
      ...before.filter((id) => !after.includes(id)),
      ...remade
        .map(plannedMealId)
        .filter((id) => before.includes(id) && after.includes(id))
    ]
    if (dropped.length > 0) onBoxesDropped(dropped)
    return {
      ...presented(
        [
          draft,
          active
        ].find((p) => p?.id === plan.id) ?? plan
      ),
      unusedBought: null
    }
  }

  /**
   * After a hand-added dinner changed: stores what the leftovers days that
   * eat from it get, so a side picked for them stays put (#341).
   */
  const settleLeftovers = () => {
    active = current(active)
    draft = current(draft)
  }

  /** Why a day of the plan can't be edited, if it can't. */
  const notEditable = (plan: Plan, date: string): string | undefined => {
    if (!plan.days.some((day) => day.date === date)) {
      return `${date} is not a day of the plan`
    }
    if (date < today()) return `${date} has passed`
    return undefined
  }

  const handle = async (request: Request): Promise<Response | undefined> => {
    const { pathname } = new URL(request.url)
    const method = request.method.toUpperCase()

    // An active plan is current until its last day has passed; then it's
    // the previous plan.
    if (active && active.lastDay < today()) {
      previous = active
      active = null
    }
    // A draft disappears once its last day has passed.
    if (draft && draft.lastDay < today()) draft = null

    if (pathname === '/api/v1/plans/current' && method === 'GET') {
      // Stored, so a side picked for an older plan stays put (#73).
      active = current(active)
      draft = current(draft)
      // Packs are assigned on every read, not stored (#69).
      const [activeNow, draftNow] = withPacks<Plan>([
        active,
        draft
      ])
      return Response.json({
        active: activeNow,
        draft: draftNow
      } satisfies CurrentPlans)
    }

    // Clearing all planned dinners (#139), see mock/clear.ts.
    if (pathname === '/api/v1/plans/current/clear' && method === 'POST') {
      ;({ active, draft } = clearedPlans(active, today()))
      emptied.active.clear()
      emptied.draft.clear()
      return Response.json({
        active,
        draft,
        unusedBought: null
      } satisfies CurrentPlansWithUnusedBought)
    }

    // The plan length suggestion (#74). Packs the active plan's dinners from
    // today on have claimed don't count.
    if (pathname === '/api/v1/plans/length-suggestion' && method === 'GET') {
      const stock = stockOf(packs())
      withPacks<Plan>(
        [
          current(active)
        ],
        stock
      )
      return Response.json(
        suggestPlanLength({
          recipes: recipes(),
          ingredients: ingredients(),
          stock,
          defaultServings: settings().defaultServings
        })
      )
    }

    // Plan editing (#67): swap two days, or re-roll one.
    const edit = pathname.match(
      /^\/api\/v1\/plans\/([^/]+)\/(swap|days\/([^/]+)\/reroll)$/
    )
    if (edit && method === 'POST') {
      const planId = decodeURIComponent(edit[1])
      const plan = [
        draft,
        active
      ].find((p) => p?.id === planId)
      if (!plan) return problem(404, 'Not Found', 'No plan with that id.')
      const dayEvents = events()
      const dayOf = (date: string) => plan.days.find((d) => d.date === date)

      if (edit[2] === 'swap') {
        const { from, to } = (await request.json()) as PlanSwap
        const error =
          notEditable(plan, from) ??
          notEditable(plan, to) ??
          (from === to ? 'from and to are the same day' : undefined) ??
          (dayAllows(kindOn(plan, from, dayEvents)).swapFrom
            ? undefined
            : `${from} doesn't cook a recipe of its own`) ??
          (dayAllows(kindOn(plan, to, dayEvents)).swapTo
            ? undefined
            : `${to} is decided by its events`)
        if (error) return problem(422, 'Unprocessable Entity', error)
        const keep = keepAll(plan)
        // A dinner moved to an empty day, or to one the planner gave
        // leftovers or ready-made meals (#315), leaves its day empty,
        // unflagged: only a cooking day's dinner comes back.
        const toKind = kindOn(plan, to, dayEvents)
        const back =
          toKind === 'cooking' ? dayOf(to)?.dinner?.recipeId : undefined
        const recipeOf = (id?: string | null) =>
          recipes().find((r) => r.id === id)
        const refused =
          refusesCooking(
            to,
            recipeOf(dayOf(from)?.dinner?.recipeId),
            dayOf(from)?.dinner?.sides
          ) ?? refusesCooking(from, recipeOf(back), dayOf(to)?.dinner?.sides)
        if (refused) return refused
        keep.set(from, back ?? null)
        keep.set(to, dayOf(from)?.dinner?.recipeId ?? null)
        // Where each dinner's extra servings go (#254): a `freezer` or
        // `none` choice goes with the dinner, a `day` choice stays with its
        // date (the dinner arriving there gets it, the one leaving gets
        // `none`), and a leftovers day the planner made is replaced, so its
        // source's extra becomes none.
        const extras = keepExtras(plan)
        const fromKept = extras.get(from)
        const toKept = extras.get(to)
        extras.delete(from)
        extras.delete(to)
        const arrive = (
          date: string,
          recipeId: string | null | undefined,
          own: KeptExtra | undefined,
          there: KeptExtra | undefined
        ) => {
          if (!recipeId) return
          if (there?.choice.use === 'day') {
            extras.set(date, {
              recipeId,
              choice: there.choice,
              // They stay with the date.
              servings: there.servings
            })
          } else if (own) {
            extras.set(date, {
              ...own,
              recipeId,
              choice:
                own.choice.use === 'day'
                  ? {
                      use: 'none'
                    }
                  : own.choice
            })
          }
        }
        arrive(to, dayOf(from)?.dinner?.recipeId, fromKept, toKept)
        arrive(from, back, toKept, fromKept)
        const replaced = dayOf(to)?.dinner?.leftoversOf
        if (replaced && toKind === 'plannerLeftovers') {
          const source = dayOf(replaced)?.dinner
          if (source?.extra) {
            extras.set(replaced, {
              recipeId: source.recipeId,
              choice: {
                use: 'none'
              }
            })
          }
        }
        // Each dinner takes its sides along (#73).
        const sides = keepSides(plan)
        const fromSides = sides.get(from)
        const toSides = sides.get(to)
        sides.delete(from)
        sides.delete(to)
        // With another varied side on a day without cooking (#342).
        const arriving = (date: string, kept: KeptSide) =>
          sides.set(
            date,
            hasNoCooking(eventsOnDate(date, dayEvents))
              ? keptWithoutCooking(kept, recipes())
              : kept
          )
        if (fromSides) arriving(to, fromSides)
        if (toSides && toKind === 'cooking') arriving(from, toSides)
        return Response.json(
          commit(
            {
              ...plan,
              days: generate(plan, keep, undefined, sides, extras)
            },
            [
              from,
              to
            ]
          )
        )
      }

      const date = decodeURIComponent(edit[3])
      const error =
        notEditable(plan, date) ??
        (dayAllows(kindOn(plan, date, dayEvents)).reroll
          ? undefined
          : `${date} is decided by its events`)
      if (error) return problem(422, 'Unprocessable Entity', error)
      const keep = keepAll(plan)
      keep.delete(date)
      const days = generate(
        plan,
        keep,
        new Map([
          [
            date,
            dayOf(date)?.dinner?.recipeId ?? ''
          ]
        ]),
        keepSides(plan),
        undefined,
        // A planner freezer day may get other boxes instead (#240).
        kindOn(plan, date, dayEvents) === 'plannerFreezer'
          ? new Set([
              date
            ])
          : undefined
      )
      if (!days.find((d) => d.date === date)?.dinner) {
        return problem(
          409,
          'Conflict',
          'No other recipe passes the rules for that day.',
          ProblemCode.NO_PASSING_RECIPE
        )
      }
      return Response.json(
        commit({
          ...plan,
          days
        })
      )
    }

    if (pathname === '/api/v1/plans' && method === 'POST') {
      // A draft may overlap the active plan (#85): it is merged in when the
      // draft is confirmed.
      const body = (await request.json()) as StartPlanBody
      const error = invalidPeriod(body, today())
      if (error) return problem(422, 'Unprocessable Entity', error)
      // The dinners added by hand in the period stay, and the other days are
      // planned around them (protein, family and recipe gaps), unless the
      // household chose to replace them (#136).
      const keepHand = body.keepHandAddedDinners ?? true
      const kept = new Map<string, KeptDay>()
      const copies = new Set<string>()
      if (keepHand) {
        for (const [date, hand] of handDays) {
          if (
            date >= body.firstDay &&
            date <= body.lastDay &&
            date >= today() &&
            hand.dinner?.recipeId
          ) {
            kept.set(date, hand.dinner.recipeId)
            copies.add(date)
          }
        }
      }
      // A copy has its recipe, servings and sides, and an extra of none: no
      // leftovers day is made on it.
      const noExtras = new Map<string, KeptExtra>(
        [
          ...copies
        ].map((date) => [
          date,
          {
            recipeId: kept.get(date) as string,
            choice: {
              use: 'none'
            }
          }
        ])
      )
      draft = {
        id: crypto.randomUUID(),
        firstDay: body.firstDay,
        lastDay: body.lastDay,
        status: 'draft',
        days: withoutExtra(
          generate(body, kept, undefined, undefined, noExtras),
          copies
        ),
        keepLaterDinners: body.keepLaterDinners ?? true,
        keepHandAddedDinners: keepHand
      } as Plan
      snapshot(draft, copies)
      emptied.draft.clear()
      return Response.json(presented(draft), {
        status: 201
      })
    }

    // Day-level endpoints (#135, assumed, used by the calendar #136): the
    // planned days of a range, and a day's candidates and dinner, with or
    // without a plan. A day of the confirmed plan goes through the plan
    // endpoints; any other day is kept by hand.
    const dayLevel = pathname.match(
      /^\/api\/v1\/plans\/days(?:\/([^/]+)\/(candidates|dinner))?$/
    )
    if (dayLevel) {
      const planned = (): Plan | null =>
        withPacks<Plan>([
          current(active)
        ])[0]
      if (!dayLevel[1] && method === 'GET') {
        const params = new URL(request.url).searchParams
        const from = params.get('from') ?? ''
        const to = params.get('to') ?? ''
        if (
          !isDay(from) ||
          !isDay(to) ||
          to < from ||
          periodLength(from, to) > 100
        ) {
          return problem(
            422,
            'Unprocessable Entity',
            'from and to must be dates, to not before from, at most 100 days apart.'
          )
        }
        return Response.json(
          [
            ...(planned()?.days ?? []),
            ...handWithPacks()
          ]
            .filter((day) => day.date >= from && day.date <= to)
            .sort((a, b) => a.date.localeCompare(b.date))
        )
      }
      if (dayLevel[1]) {
        const date = decodeURIComponent(dayLevel[1])
        if (!isDay(date)) {
          return problem(
            422,
            'Unprocessable Entity',
            'date must be YYYY-MM-DD.'
          )
        }
        const inPlan =
          active && active.firstDay <= date && date <= active.lastDay
        if (inPlan && active) {
          // The same result as the plan's own endpoint.
          const answer = await handle(
            new Request(
              new URL(
                `/api/v1/plans/${active.id}/days/${date}/${dayLevel[2]}`,
                request.url
              ),
              {
                method,
                headers: request.headers,
                body: method === 'PUT' ? await request.text() : undefined
              }
            )
          )
          if (!answer?.ok || dayLevel[2] === 'candidates') return answer
          const plan = (await answer.json()) as PlanWithUnusedBought
          if (method === 'DELETE') {
            return Response.json({
              unusedBought: plan.unusedBought
            } satisfies UnusedBoughtAnswer)
          }
          return Response.json({
            ...plan.days.find((d) => d.date === date),
            unusedBought: plan.unusedBought
          })
        }
        if (dayLevel[2] === 'candidates' && method === 'GET') {
          const own = settings().defaultServings
          const servings = (active?.days ?? [])
            .filter((d) => d.dinner?.leftoversOf === date)
            .reduce((sum, d) => sum + (d.dinner?.servings ?? 0), own)
          return Response.json(
            rankCandidates(
              [
                ...(active?.days ?? []),
                ...handDays.values()
              ],
              date,
              {
                // The day's own dinner gives its packs back.
                stock: stockWithout(HAND_PLAN_ID, (d) => d.date === date),
                // A hand-added dinner's extra is always none.
                servingsWith: () => servings,
                recipes: recipes(),
                settings: settings(),
                earlier: earlierThan({
                  firstDay: date,
                  lastDay: date
                }),
                events: events(),
                ingredients: ingredients()
              }
            ) satisfies SlotCandidate[]
          )
        }
        if (dayLevel[2] === 'dinner' && method === 'DELETE') {
          if (date < today()) {
            return problem(422, 'Unprocessable Entity', 'The day has passed.')
          }
          if (decidingEvent(eventsOnDate(date, events()))) {
            return problem(
              422,
              'Unprocessable Entity',
              'A no-dinner or leftovers day takes no recipe.'
            )
          }
          // A date with no day is a no-op.
          handDays.delete(date)
          settleLeftovers()
          return Response.json({
            unusedBought: null
          } satisfies UnusedBoughtAnswer)
        }
        if (dayLevel[2] === 'dinner' && method === 'PUT') {
          const { recipeId } = (await request.json()) as {
            recipeId: string
          }
          const recipe = recipes().find((r) => r.id === recipeId)
          const error =
            date < today()
              ? 'The day has passed.'
              : decidingEvent(eventsOnDate(date, events()))
                ? 'A no-dinner or leftovers day takes no recipe.'
                : !recipe || recipe.isSide
                  ? 'recipeId must be a main recipe.'
                  : undefined
          if (error) return problem(422, 'Unprocessable Entity', error)
          const refused = refusesCooking(date, recipe)
          if (refused) return refused
          const day = handDay(date, recipeId)
          handDays.set(date, day)
          settleLeftovers()
          return Response.json({
            ...(handWithPacks().find((held) => held.date === date) ?? day),
            unusedBought: null
          } satisfies PlanDayWithUnusedBought)
        }
      }
      return undefined
    }

    // The empty-slot picker (#65): a day's candidates, and placing one.
    // And a day's sides (#73).
    const dayMatch = pathname.match(
      /^\/api\/v1\/plans\/([^/]+)\/days\/([^/]+)\/(candidates|dinner|sides|extra)$/
    )
    if (dayMatch) {
      const planId = decodeURIComponent(dayMatch[1])
      const date = decodeURIComponent(dayMatch[2])
      const plan = [
        draft,
        active
      ].find((p) => p?.id === planId)
      if (!plan?.days.some((day) => day.date === date)) {
        return problem(404, 'Not Found', 'No such day in a current plan.')
      }
      if (dayMatch[3] === 'candidates' && method === 'GET') {
        // The stock the other days leave (#69): the day's own dinner gives
        // its packs back while it's being replaced.
        const stock = stockWithout(plan.id, (d) => d.date === date)
        // As if the recipe was placed, with a new extra (#411).
        const servingsWith = (recipe: Recipe) => {
          const keep = keepAll(plan)
          keep.set(date, recipe.id)
          const extras = keepExtras(plan)
          extras.delete(date)
          return (
            generate(
              plan,
              keep,
              undefined,
              keepSides(plan),
              extras,
              undefined,
              {
                placed: date
              }
            ).find((d) => d.date === date)?.dinner?.servings ??
            settings().defaultServings
          )
        }
        return Response.json(
          rankCandidates(plan.days, date, {
            stock,
            servingsWith,
            recipes: recipes(),
            settings: settings(),
            earlier: earlierThan(plan),
            events: events(),
            ingredients: ingredients(),
            protein:
              new URL(request.url).searchParams.get('protein') ?? undefined
          }) satisfies SlotCandidate[]
        )
      }
      if (dayMatch[3] === 'sides' && method === 'PUT') {
        const wanted: DaySide[] = ((await request.json()) as PlanDaySides).sides
        const day = plan.days.find((d) => d.date === date)
        const recipe = recipes().find((r) => r.id === day?.dinner?.recipeId)
        // What the day it eats from has, to eat as leftovers (#341).
        const cooked = day?.dinner?.leftoversOf
          ? ([
              ...plan.days,
              ...outsideOf(plan)
            ].find((d) => d.date === day.dinner?.leftoversOf)?.dinner?.sides ??
            [])
          : []
        const error =
          notEditable(plan, date) ??
          (day?.dinner && dayAllows(kindOn(plan, date, events())).side
            ? undefined
            : `${date} has no sides to change`) ??
          sidesProblem(
            wanted,
            recipe ? usableSides(recipe, recipes()) : [],
            day?.dinner?.sides ?? [],
            cooked
          )
        if (error) return problem(422, 'Unprocessable Entity', error)
        const sides = keepSides(plan)
        sides.set(date, {
          recipeId: recipe?.id ?? '',
          source: sides.get(date)?.source,
          sides: chosenSides(
            wanted,
            day?.dinner?.sides ?? [],
            cooked,
            recipes()
          )
        })
        return Response.json(
          commit({
            ...plan,
            days: generate(plan, keepAll(plan), undefined, sides)
          })
        )
      }
      if (dayMatch[3] === 'extra' && method === 'PUT') {
        // Where a day's extra servings go (#71).
        const choice = (await request.json()) as PlanDayExtra
        const day = plan.days.find((d) => d.date === date)
        const recipe = recipes().find((r) => r.id === day?.dinner?.recipeId)
        const dayEvents = events()
        const error =
          notEditable(plan, date) ??
          (dayAllows(kindOn(plan, date, dayEvents)).extra &&
          day?.dinner?.extra &&
          recipe
            ? undefined
            : `${date} has no extra servings to place`) ??
          (choice.use === 'freezer' && !recipe?.freezable
            ? 'The recipe can’t be frozen.'
            : undefined) ??
          (choice.use === 'day' &&
          !leftoversDaysFor(plan.days, date, dayEvents, today()).some(
            (d) => d.date === choice.date
          )
            ? `${choice.date} can’t eat the leftovers`
            : undefined) ??
          ([
            'day',
            'freezer',
            'none'
          ].includes(choice.use)
            ? undefined
            : 'use must be day, freezer or none')
        if (error || !recipe) {
          return problem(422, 'Unprocessable Entity', error ?? 'No recipe.')
        }
        // A box a later day eats can't be taken back (#71).
        const eatenOn = dayEvents.find(
          (e) =>
            e.kind === 'needLeftovers' &&
            e.source.from === 'freezer' &&
            e.source.mealIds.includes(plannedMealId(date))
        )?.date
        if (
          day?.dinner?.extra?.use === 'freezer' &&
          choice.use !== 'freezer' &&
          eatenOn
        ) {
          return problem(
            409,
            'Conflict',
            `The box this dinner freezes is planned for ${eatenOn}.`,
            ProblemCode.PLANNED_MEAL_RESERVED
          )
        }
        const had = day?.dinner?.extra
        if (
          had?.use === choice.use &&
          (choice.use !== 'day' || had.date === choice.date)
        ) {
          return Response.json({
            ...presented(plan),
            unusedBought: null
          } satisfies PlanWithUnusedBought)
        }
        const extras = keepExtras(plan)
        extras.set(date, {
          recipeId: recipe.id,
          choice:
            choice.use === 'day'
              ? {
                  use: 'day',
                  date: choice.date
                }
              : {
                  use: choice.use
                }
        })
        // The day that eats the leftovers gives up its own dinner.
        const keep = keepAll(plan)
        if (choice.use === 'day') keep.delete(choice.date)
        return Response.json(
          commit({
            ...plan,
            days: generate(
              plan,
              keep,
              undefined,
              keepSides(plan),
              extras,
              undefined,
              {
                // The day that ate them gets something else (#342).
                notFrom: new Set([
                  date
                ])
              }
            )
          })
        )
      }
      if (dayMatch[3] === 'dinner' && method === 'DELETE') {
        const blocked = !!decidingEvent(eventsOnDate(date, events()))
        if (date < today() || blocked) {
          return problem(
            422,
            'Unprocessable Entity',
            date < today()
              ? 'The day has passed.'
              : 'A no-dinner or leftovers day is decided by its condition.'
          )
        }
        // The day stays empty, without a flag, until a recipe is picked.
        const keep = keepAll(plan)
        keep.set(date, null)
        return Response.json(
          commit({
            ...plan,
            days: generate(plan, keep, undefined, keepSides(plan))
          })
        )
      }
      if (dayMatch[3] === 'dinner' && method === 'PUT') {
        const { recipeId } = (await request.json()) as {
          recipeId: string
        }
        const recipe = recipes().find((r) => r.id === recipeId)
        const blocked = !!decidingEvent(eventsOnDate(date, events()))
        const error =
          date < today()
            ? 'The day has passed.'
            : blocked
              ? 'A no-dinner or leftovers day takes no recipe.'
              : !recipe || recipe.isSide
                ? 'recipeId must be a main recipe.'
                : undefined
        if (error) return problem(422, 'Unprocessable Entity', error)
        // Placing the recipe the day already cooks changes nothing: its
        // servings and side stay (#220).
        const current = plan.days.find((d) => d.date === date)?.dinner
        if (
          current?.recipeId === recipeId &&
          kindOn(plan, date, events()) === 'cooking'
        ) {
          return Response.json({
            ...presented(plan),
            unusedBought: null
          } satisfies PlanWithUnusedBought)
        }
        const refused = refusesCooking(date, recipe)
        if (refused) return refused
        // Every other day keeps its dinner; leftovers of this day follow.
        // A leftovers day the planner made becomes a cooking day (#71).
        const keep = keepAll(plan)
        keep.set(date, recipeId)
        return Response.json(
          commit({
            ...plan,
            days: generate(
              plan,
              keep,
              undefined,
              keepSides(plan),
              undefined,
              undefined,
              {
                placed: date
              }
            )
          })
        )
      }
      return undefined
    }

    const match = pathname.match(/^\/api\/v1\/plans\/([^/]+)(\/confirm)?$/)
    if (!match) return undefined
    const id = decodeURIComponent(match[1])

    if (match[2] && method === 'POST') {
      if (draft?.id !== id) {
        return problem(404, 'Not Found', 'No draft plan with that id.')
      }
      // Confirming merges the draft into the active plan (#85).
      active = mergePlans(
        active,
        draft,
        draft.keepLaterDinners ?? true,
        today()
      )
      // The hand-added days in the period from today on (#135). Kept, an
      // untouched copy takes the hand-added day as it is now (an empty day if
      // it is gone), and a day the draft's operations changed wins. A
      // hand-added day put there after the draft started replaces the
      // draft's unedited day. Replaced, they are all deleted. Past ones stay.
      const keepsHand = draft.keepHandAddedDinners ?? true
      const edited = (date: string) =>
        signature(draft?.days.find((d) => d.date === date)) !==
        proposed.get(date)
      const takes = new Map<string, PlanDay>()
      if (keepsHand) {
        for (const date of copied) {
          if (date < today() || edited(date)) continue
          // Cooked bigger for a day without cooking in the draft (#342).
          const copy = draft.days.find((d) => d.date === date)?.dinner
          if (
            copy?.extra?.use === 'day' &&
            copy.recipeId === handDays.get(date)?.dinner?.recipeId
          ) {
            continue
          }
          takes.set(
            date,
            handDays.get(date) ?? {
              date,
              dinner: null,
              noSuitableOption: null,
              brokenRules: []
            }
          )
        }
        for (const [date, hand] of handDays) {
          if (
            date >= today() &&
            date >= draft.firstDay &&
            date <= draft.lastDay &&
            !copied.has(date) &&
            !edited(date)
          ) {
            takes.set(date, hand)
          }
        }
      }
      active = {
        ...active,
        days: active.days.map((day) => takes.get(day.date) ?? day)
      }
      for (const date of [
        ...handDays.keys()
      ]) {
        if (
          date >= today() &&
          date >= draft.firstDay &&
          date <= draft.lastDay
        ) {
          handDays.delete(date)
        }
      }
      for (const { date } of draft.days) {
        if (emptied.draft.has(date)) emptied.active.add(date)
        else if (date >= today()) emptied.active.delete(date)
      }
      emptied.draft.clear()
      copied = new Set()
      proposed = new Map()
      draft = null
      return Response.json({
        ...presented(active),
        unusedBought: null
      } satisfies PlanWithUnusedBought)
    }

    if (!match[2] && method === 'DELETE') {
      if (active?.id === id) {
        return problem(409, 'Conflict', 'An active plan can’t be discarded.')
      }
      if (draft?.id !== id) {
        return problem(404, 'Not Found', 'No draft plan with that id.')
      }
      draft = null
      return new Response(null, {
        status: 204
      })
    }
    return undefined
  }

  return Object.assign(handle, {
    /**
     * The boxes the plans will freeze (#71): one per dinner whose extra
     * servings go to the freezer. Where the draft overlaps the active plan,
     * the draft's day counts, as it replaces the active one on confirming.
     */
    plannedMeals: plannedMealsOf,
    /**
     * The day the planner reserved a box for (#240), or null. Where the
     * draft overlaps the active plan, the draft's day counts.
     */
    plannedBy(mealId: string): string | null {
      let date: string | null = null
      for (const plan of [
        active,
        draft
      ]) {
        for (const day of plan?.days ?? []) {
          const uses = day.dinner?.fromFreezer.some((p) => p.mealId === mealId)
          if (uses) date = day.date
          else if (plan === draft && date === day.date) date = null
        }
      }
      return date
    },
    /**
     * What the active plan's days from today on hold of each pack, by pack
     * id (#20). The freezer list takes it out of the packs.
     */
    heldPacks(): Map<string, number> {
      const held = new Map<string, number>()
      const [activeNow] = withPacks<Plan>([
        current(active)
      ])
      // The hand-added days hold theirs too (#135).
      for (const day of [
        ...(activeNow?.days ?? []),
        ...handWithPacks()
      ]) {
        if (day.date < today()) continue
        for (const pack of day.dinner?.packs ?? []) {
          held.set(pack.packId, (held.get(pack.packId) ?? 0) + pack.amount)
        }
      }
      return held
    },
    /**
     * Whether a day of the active plan from today on has reserved the box
     * (#20): it leaves the box list while the day holds it.
     */
    holdsMeal(mealId: string): boolean {
      return (active?.days ?? []).some(
        (day) =>
          day.date >= today() &&
          day.dinner?.fromFreezer.some((p) => p.mealId === mealId)
      )
    },
    /**
     * Brings these days of the draft, the active plan and the hand-added ones
     * in line with their events, which were `before` until now (#379).
     */
    followEvents(dates: string[], before: PlanEvent[]) {
      const boxes = plannedMealsOf().map((meal) => meal.id)
      settleHandDays(dates)
      const touches = (plan: Plan) =>
        dates.some((date) => date >= plan.firstDay && date <= plan.lastDay)
      const remade = new Set<string>()
      if (active && touches(active)) {
        const followed = follow(active, dates, before)
        active = followed.plan
        for (const date of followed.again) remade.add(date)
      }
      if (draft && touches(draft)) {
        const followed = follow(draft, dates, before)
        // Where both plans have a date, its planned box is the draft's.
        for (const { date } of draft.days) remade.delete(date)
        draft = followed.plan
        for (const date of followed.again) remade.add(date)
      }
      // A new dinner's box isn't the one an event reserved (#254).
      const left = plannedMealsOf().map((meal) => meal.id)
      const dropped = boxes.filter(
        (id) =>
          !left.includes(id) ||
          [
            ...remade
          ].some((date) => plannedMealId(date) === id)
      )
      if (dropped.length > 0) onBoxesDropped(dropped)
    }
  })
}
