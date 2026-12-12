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
// read (pack-assignment.ts), the active plan first, then the draft from
// what's left. The planner doesn't prefer covered recipes yet; the picker
// ranks by coverage and can keep proteins with an unclaimed pack.
//
// Sides (#73): each cooking day gets one of its recipe's preferred sides,
// preferring one that reuses an ingredient the plan already needs, and keeps
// it on later reads and edits while the day keeps its recipe. A leftovers
// day has its cooking day's side; a freezer day has none.
import type { FreezerPack } from '@/features/freezer/api'
import type { FreezerMeal } from '@/features/freezer/meals-api'
import type { Ingredient } from '@/features/ingredients/api'
import type { PreferredSide, Recipe } from '@/features/recipes/api'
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
  type PlanDaySide,
  type PlanPeriod,
  type PlanSwap,
  type SlotRule,
  type StartPlanBody
} from './api'
import {
  daysBetween,
  daysOf,
  isDay,
  periodLength,
  today,
  weekdayIndex
} from './dates'
import type { PlanEvent, PlanEventKind } from './events-api'
import { mergePlans } from './overlap'
import {
  assignPacks,
  COVERAGE_RANK,
  coverageOf,
  type Stock,
  stockOf
} from './pack-assignment'
import type {
  CandidateRule,
  PlaceDinner,
  SlotCandidate
} from './slot-picker-api'

function problem(status: number, title: string, detail: string) {
  return Response.json(
    {
      status,
      title,
      detail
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
   * Recipes to keep, by date: a recipe id, an empty day's flag, or null for
   * an empty day without one. Days not listed get a new proposal; a
   * leftovers or no-dinner day is never kept.
   */
  keep?: Map<string, string | NoSuitableOption | null>
  /** A recipe a day mustn't get, by date: its dinner before a re-roll. */
  exclude?: Map<string, string>
  /**
   * Sides to keep, by date (#73). A day keeps its side while it cooks the
   * same recipe and the side is still one of the recipe's; otherwise it
   * gets a new one.
   */
  sides?: Map<string, KeptSide>
  random?: () => number
}

/** A day's side, with the recipe it was picked for. */
export type KeptSide = {
  recipeId: string
  side: PreferredSide | null
}

/** Whether two sides are the same ingredient or recipe. */
export function sameSide(a: PreferredSide, b: PreferredSide): boolean {
  return a.kind === 'ingredient'
    ? b.kind === 'ingredient' && a.ingredientId === b.ingredientId
    : b.kind === 'recipe' && a.recipeId === b.recipeId
}

/**
 * A recipe's sides the planner can use: an ingredient, or a side recipe
 * that still exists.
 */
function usableSides(recipe: Recipe, recipes: Recipe[]): PreferredSide[] {
  return recipe.sides.filter(
    (side) =>
      side.kind === 'ingredient' ||
      recipes.some((r) => r.id === side.recipeId && r.isSide)
  )
}

/**
 * Gives each cooking day one of its recipe's sides (#73), in date order:
 * a kept side when it still fits, otherwise a random one, preferring one
 * that reuses an ingredient the plan already needs (the dinners' and the
 * sides picked so far). Leftovers days get their cooking day's side.
 */
function pickSides<D extends Pick<PlanDay, 'date' | 'dinner'>>(
  days: D[],
  recipes: Recipe[],
  kept: Map<string, KeptSide>,
  random: () => number
): void {
  const recipeOf = (id: string) => recipes.find((r) => r.id === id)
  const cooking = days.filter(
    (day) =>
      day.dinner && !day.dinner.leftoversOf && !day.dinner.fromFreezer.length
  )
  const needed = new Set(
    cooking.flatMap(
      (day) =>
        recipeOf(day.dinner?.recipeId ?? '')?.lines.map(
          (line) => line.ingredientId
        ) ?? []
    )
  )
  const ingredientsOf = (side: PreferredSide) =>
    side.kind === 'ingredient'
      ? [
          side.ingredientId
        ]
      : (recipeOf(side.recipeId)?.lines.map((line) => line.ingredientId) ?? [])

  for (const day of cooking) {
    if (!day.dinner) continue
    const recipe = recipeOf(day.dinner.recipeId)
    const options = recipe ? usableSides(recipe, recipes) : []
    const keep = kept.get(day.date)
    let side: PreferredSide | null
    if (
      keep &&
      keep.recipeId === day.dinner.recipeId &&
      (keep.side === null ||
        options.some((option) => keep.side && sameSide(option, keep.side)))
    ) {
      side = keep.side
    } else {
      const reusing = options.filter((option) =>
        ingredientsOf(option).some((id) => needed.has(id))
      )
      const pool = reusing.length > 0 ? reusing : options
      side = pool[Math.floor(random() * pool.length)] ?? null
    }
    day.dinner.side = side
    if (side) for (const id of ingredientsOf(side)) needed.add(id)
  }
  for (const day of days) {
    if (!day.dinner?.leftoversOf) continue
    const cooked = days.find((d) => d.date === day.dinner?.leftoversOf)
    day.dinner.side = cooked?.dinner?.side ?? null
  }
}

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

  /** Whether a recipe matching `matches` is planned within `gap` days. */
  const plannedNear = (
    date: string,
    gap: number,
    matches: (recipeId: string) => boolean
  ) =>
    planned.some(
      (p) =>
        p.date !== date &&
        Math.abs(daysBetween(p.date, date)) <= gap &&
        matches(p.recipeId)
    )

  const limitOn = (date: string) => {
    const limit = eventsOn(date).find((e) => e.kind === 'limitedTime')
    return limit?.kind === 'limitedTime' ? limit.maxMinutes : null
  }
  // A time limit condition replaces the weekday's limit, up or down (#67).
  const weekdayMaxOn = (date: string) =>
    limitOn(date) !== null
      ? null
      : (settings.maxCookingMinutes[WEEKDAYS[weekdayIndex(date)]] ?? null)

  /** The rules a candidate recipe breaks on the day. */
  const broken = (recipe: Recipe, date: string) => {
    const limit = limitOn(date)
    const weekdayMax = weekdayMaxOn(date)
    const protein = proteinOf.get(recipe.id)
    return {
      limitedTime: limit !== null && recipe.cookingMinutes > limit,
      weekdayTime: weekdayMax !== null && recipe.cookingMinutes > weekdayMax,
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
        settings.recipeGapDays,
        (id) => id === recipe.id
      )
    }
  }

  return {
    proteinOf,
    limitOn,
    weekdayMaxOn,
    broken
  }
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
    sides = new Map(),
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
      day.dinner && !day.dinner.leftoversOf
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
  const { proteinOf, limitOn, weekdayMaxOn, broken } = checker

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
    const reasons: SlotRule[] = []
    const limit = limitOn(date)
    if (limit !== null && results.some((r) => r.broken.limitedTime)) {
      reasons.push({
        rule: 'limitedTime',
        maxMinutes: limit
      })
    }
    const weekdayMax = weekdayMaxOn(date)
    if (weekdayMax !== null && results.some((r) => r.broken.weekdayTime)) {
      reasons.push({
        rule: 'weekdayTime',
        maxMinutes: weekdayMax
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
        (specialTag !== undefined
          ? recipe.specialTags.some((tag) => sameTag(tag, specialTag))
          : recipe.specialTags.length === 0)
    )
    const passing = candidates.filter((recipe) =>
      Object.values(broken(recipe, date)).every((breaks) => !breaks)
    )
    const recipe = passing[Math.floor(random() * passing.length)]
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

  const days: Omit<PlanDay, 'brokenRules'>[] = []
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
                servings: fromFreezer.reduce((sum, m) => sum + m.servings, 0),
                leftoversOf: null,
                fromFreezer,
                packs: [],
                side: null
              }
            : null,
          noSuitableOption: null
        })
        continue
      }
      const cooked = days.find((d) => d.date === source.date)?.dinner
      days.push({
        date,
        dinner:
          cooked && !cooked.leftoversOf && cooked.fromFreezer.length === 0
            ? {
                recipeId: cooked.recipeId,
                servings: servingsOn(date),
                leftoversOf: source.date,
                fromFreezer: [],
                packs: [],
                side: null
              }
            : null,
        noSuitableOption: null
      })
      continue
    }
    const picked = keep.has(date) ? (keep.get(date) ?? null) : pick(date)
    days.push({
      date,
      dinner:
        typeof picked === 'string'
          ? {
              recipeId: picked,
              servings: servingsOn(date),
              leftoversOf: null,
              fromFreezer: [],
              packs: [],
              side: null
            }
          : null,
      noSuitableOption: typeof picked === 'string' ? null : picked
    })
  }
  // A cooking day is cooked bigger by the servings of its leftovers days.
  for (const day of days) {
    if (day.dinner?.leftoversOf) {
      const cooked = days.find((d) => d.date === day.dinner?.leftoversOf)
      if (cooked?.dinner) cooked.dinner.servings += day.dinner.servings
    }
  }
  pickSides(days, recipes, sides, random)

  // The rules each cooking day's dinner breaks (#67): only a dinner placed
  // by hand can break any. Leftovers and freezer days are exempt.
  return days.map((day) => {
    const recipe = recipes.find((r) => r.id === day.dinner?.recipeId)
    return {
      ...day,
      brokenRules:
        recipe && !day.dinner?.leftoversOf && !day.dinner?.fromFreezer.length
          ? rulesFor(recipe, day.date, checker, events)
          : []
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
  { proteinOf, limitOn, weekdayMaxOn, broken }: ReturnType<typeof ruleChecker>,
  events: PlanEvent[]
): CandidateRule[] {
  const special = events.find((e) => e.date === date && e.kind === 'special')
  const specialTag = special?.kind === 'special' ? special.tag : undefined
  const breaks = broken(recipe, date)
  const main = proteinOf.get(recipe.id)
  const rules: CandidateRule[] = []
  if (breaks.limitedTime) {
    rules.push({
      rule: 'limitedTime',
      maxMinutes: limitOn(date) ?? 0
    })
  }
  if (breaks.weekdayTime) {
    rules.push({
      rule: 'weekdayTime',
      maxMinutes: weekdayMaxOn(date) ?? 0
    })
  }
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
 * leftovers or no-dinner day is worked out again from its events anyway.
 */
function keepAll(plan: Plan): Map<string, string | NoSuitableOption | null> {
  return new Map(
    plan.days.map((day) => [
      day.date,
      day.dinner?.recipeId ?? day.noSuitableOption
    ])
  )
}

/** Each cooking day's side, for keeping it with its recipe (#73). */
function keepSides(plan: Plan): Map<string, KeptSide> {
  return new Map(
    plan.days.flatMap((day) =>
      day.dinner && !day.dinner.leftoversOf && !day.dinner.fromFreezer.length
        ? [
            [
              day.date,
              {
                recipeId: day.dinner.recipeId,
                // A plan from before #73 has no side yet: pick one.
                side: day.dinner.side
              }
            ] as const
          ].filter(([, kept]) => kept.side !== undefined)
        : []
    )
  )
}

/** A day an event decides: no dinner, or leftovers. */
function locked(date: string, events: PlanEvent[]): boolean {
  return events.some(
    (e) =>
      e.date === date && (e.kind === 'noDinner' || e.kind === 'needLeftovers')
  )
}

/** Whether a day cooks a recipe of its own, so it can be swapped. */
function cooks(day: PlanDay | undefined, events: PlanEvent[]): boolean {
  return (
    !!day?.dinner &&
    !day.dinner.leftoversOf &&
    day.dinner.fromFreezer.length === 0 &&
    !locked(day.date, events)
  )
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
  /** The day's servings, for how much of the stock a recipe needs (#69). */
  servings?: number
}

const collator = new Intl.Collator('sv')

/**
 * Every main recipe for a day of the plan with the rules it would break
 * there, fewest first, then the best freezer coverage (#69), then A–Ö
 * (#65). The gaps count the plan's other cooked dinners and the earlier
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
    servings = settings.defaultServings
  }: CandidateOptions
): SlotCandidate[] {
  const planned: Planned[] = [
    ...earlier,
    ...days
  ].flatMap((day) =>
    day.date !== date &&
    day.dinner &&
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

  return recipes
    .filter((recipe) => !recipe.isSide)
    .map((recipe) => ({
      recipe,
      rules: rulesFor(recipe, date, checker, events),
      ...coverageOf(recipe, servings, stock, ingredients)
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
  plans = {
    active: null,
    draft: null
  },
  previous = null
}: PlanMockOptions) {
  let { active, draft } = plans
  let nextId = 1

  /** The other plans' days before `plan` starts, for the gaps. */
  const earlierThan = (
    plan: PlanPeriod & {
      id?: string
    }
  ): PlanDay[] =>
    [
      previous,
      active
    ].flatMap((other) =>
      other && other.id !== plan.id
        ? other.days.filter((day) => day.date < plan.firstDay)
        : []
    )

  const generate = (
    plan: PlanPeriod & {
      id?: string
    },
    keep?: Map<string, string | NoSuitableOption | null>,
    exclude?: Map<string, string>,
    sides?: Map<string, KeptSide>
  ) =>
    generateDays(plan, {
      recipes: recipes(),
      settings: settings(),
      earlier: earlierThan(plan),
      events: events(),
      meals: meals(),
      ingredients: ingredients(),
      keep,
      exclude,
      sides
    })

  /**
   * Proposes the given days again in a plan, keeping every other day's
   * recipe, as the backend does when an event changes (#61).
   */
  const repropose = <P extends Plan>(plan: P, dates: string[]): P => {
    const keep = keepAll(plan)
    for (const date of dates) keep.delete(date)
    return {
      ...plan,
      days: generate(plan, keep, undefined, keepSides(plan))
    }
  }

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
   * The plans with each dinner's packs (#69): the active plan claims first,
   * then the draft from what's left. Uses the stock up.
   */
  const withPacks = <P extends Plan>(
    list: (P | null)[],
    stock: Stock = stockOf(packs())
  ): (P | null)[] => {
    const assigned = assignPacks(
      list.filter((plan): plan is P => plan !== null),
      stock,
      {
        recipes: recipes(),
        ingredients: ingredients(),
        today: today()
      }
    )
    return list.map(
      (plan) => plan && (assigned.find((a) => a.id === plan.id) ?? plan)
    )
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
      draft = {
        ...plan,
        keepLaterDinners: draft?.keepLaterDinners ?? true
      }
    } else active = plan
    return plan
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
        draft: draftNow && {
          ...draftNow,
          keepLaterDinners: draft?.keepLaterDinners ?? true
        }
      } satisfies CurrentPlans)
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
          (cooks(dayOf(from), dayEvents)
            ? undefined
            : `${from} doesn't cook a recipe of its own`) ??
          (locked(to, dayEvents) ||
          (dayOf(to)?.dinner && !cooks(dayOf(to), dayEvents))
            ? `${to} is decided by its events`
            : undefined)
        if (error) return problem(422, 'Unprocessable Entity', error)
        const keep = keepAll(plan)
        // A dinner moved to an empty day leaves its day empty, unflagged.
        keep.set(from, dayOf(to)?.dinner?.recipeId ?? null)
        keep.set(to, dayOf(from)?.dinner?.recipeId ?? null)
        // Each dinner takes its side along (#73).
        const sides = keepSides(plan)
        const fromSide = sides.get(from)
        const toSide = sides.get(to)
        sides.delete(from)
        sides.delete(to)
        if (fromSide) sides.set(to, fromSide)
        if (toSide) sides.set(from, toSide)
        return Response.json(
          presented(
            save({
              ...plan,
              days: generate(plan, keep, undefined, sides)
            })
          )
        )
      }

      const date = decodeURIComponent(edit[3])
      const error =
        notEditable(plan, date) ??
        (cooks(dayOf(date), dayEvents)
          ? undefined
          : `${date} doesn't cook a recipe of its own`)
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
        keepSides(plan)
      )
      if (!days.find((d) => d.date === date)?.dinner) {
        return problem(
          409,
          'Conflict',
          'No other recipe passes the rules for that day.'
        )
      }
      return Response.json(
        presented(
          save({
            ...plan,
            days
          })
        )
      )
    }

    if (pathname === '/api/v1/plans' && method === 'POST') {
      // A draft may overlap the active plan (#85): it is merged in when the
      // draft is confirmed.
      const body = (await request.json()) as StartPlanBody
      const error = invalidPeriod(body, today())
      if (error) return problem(422, 'Unprocessable Entity', error)
      draft = {
        id: `plan-mock-${nextId++}`,
        firstDay: body.firstDay,
        lastDay: body.lastDay,
        status: 'draft',
        days: generate(body),
        keepLaterDinners: body.keepLaterDinners ?? true
      }
      return Response.json(presented(draft), {
        status: 201
      })
    }

    // The empty-slot picker (#65): a day's candidates, and placing one.
    // And a day's side (#73).
    const dayMatch = pathname.match(
      /^\/api\/v1\/plans\/([^/]+)\/days\/([^/]+)\/(candidates|dinner|side)$/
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
        const stock = stockOf(packs())
        withPacks(
          [
            active,
            draft
          ].map(
            (p) =>
              p && {
                ...p,
                days:
                  p.id === plan.id
                    ? p.days.map((d) =>
                        d.date === date
                          ? {
                              ...d,
                              dinner: null
                            }
                          : d
                      )
                    : p.days
              }
          ),
          stock
        )
        const day = plan.days.find((d) => d.date === date)
        const more = events().find(
          (e) => e.date === date && e.kind === 'moreServings'
        )
        return Response.json(
          rankCandidates(plan.days, date, {
            stock,
            servings:
              day?.dinner?.servings ??
              (more?.kind === 'moreServings'
                ? more.servings
                : settings().defaultServings),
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
      if (dayMatch[3] === 'side' && method === 'PUT') {
        const { side } = (await request.json()) as PlanDaySide
        const day = plan.days.find((d) => d.date === date)
        const recipe = recipes().find((r) => r.id === day?.dinner?.recipeId)
        const error =
          notEditable(plan, date) ??
          (cooks(day, events())
            ? undefined
            : `${date} doesn't cook a recipe of its own`) ??
          (side === null ||
          (recipe &&
            usableSides(recipe, recipes()).some((option) =>
              sameSide(option, side)
            ))
            ? undefined
            : 'side must be one of the recipe’s preferred sides.')
        if (error) return problem(422, 'Unprocessable Entity', error)
        const sides = keepSides(plan)
        sides.set(date, {
          recipeId: recipe?.id ?? '',
          side
        })
        return Response.json(
          presented(
            save({
              ...plan,
              days: generate(plan, keepAll(plan), undefined, sides)
            })
          )
        )
      }
      if (dayMatch[3] === 'dinner' && method === 'PUT') {
        const { recipeId } = (await request.json()) as PlaceDinner
        const recipe = recipes().find((r) => r.id === recipeId)
        const blocked = events().some(
          (e) =>
            e.date === date &&
            (e.kind === 'noDinner' || e.kind === 'needLeftovers')
        )
        const error =
          date < today()
            ? 'The day has passed.'
            : blocked
              ? 'A no-dinner or leftovers day takes no recipe.'
              : !recipe || recipe.isSide
                ? 'recipeId must be a main recipe.'
                : undefined
        if (error) return problem(422, 'Unprocessable Entity', error)
        // Every other day keeps its dinner; leftovers of this day follow.
        const placed: Plan = {
          ...plan,
          days: generate(
            plan,
            new Map(
              plan.days.map((day) => [
                day.date,
                day.date === date
                  ? recipeId
                  : (day.dinner?.recipeId ?? day.noSuitableOption)
              ])
            ),
            undefined,
            keepSides(plan)
          )
        }
        if (draft && plan === draft) {
          draft = {
            ...draft,
            days: placed.days
          }
        } else active = placed
        return Response.json(presented(placed))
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
      const { keepLaterDinners, ...proposal } = draft
      active = mergePlans(active, proposal, keepLaterDinners)
      draft = null
      return Response.json(presented(active))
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
    /** Re-proposes these dates in the draft and the active plan. */
    reproposeDays(dates: string[]) {
      const touches = (plan: Plan) =>
        dates.some((date) => date >= plan.firstDay && date <= plan.lastDay)
      if (draft && touches(draft)) draft = repropose(draft, dates)
      if (active && touches(active)) active = repropose(active, dates)
    }
  })
}
