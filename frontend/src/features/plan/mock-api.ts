// PROVISIONAL (#59): an in-memory stand-in for the plan endpoints until the
// backend (#58) serves them. TODO(#58): delete with the provisional api.ts.
// It is loaded only when VITE_MOCK_API=true (see src/api/mocks.ts). Plans
// live for the page's lifetime and reset on reload.
//
// The generator is a simple stand-in for the real one: each day gets a
// random recipe that passes the day's events (#61), the weekday's longest
// cooking time and the recipe, exact-protein and protein-family gaps, at
// the default servings or the event's. The gaps look back into the
// previous plan. A day where no recipe passes stays empty, flagged No
// suitable option with the rules that ruled recipes out (#63).
import type { FreezerMeal } from '@/features/freezer/meals-api'
import type { Ingredient } from '@/features/ingredients/api'
import type { Recipe } from '@/features/recipes/api'
import {
  pickMainProtein,
  proteinIngredients,
  sameTag
} from '@/features/recipes/protein'
import {
  DEFAULT_SETTINGS,
  type HouseholdSettings,
  WEEKDAYS
} from '@/features/settings/settings'
import {
  type CurrentPlans,
  MAX_PLAN_DAYS,
  type NoSuitableOption,
  type Plan,
  type PlanDay,
  type PlanPeriod,
  type SlotRule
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
import type {
  CandidateRule,
  PlaceDinner,
  SlotCandidate
} from './slot-picker-api'

/**
 * The settings mock (#43) keeps each household's settings in localStorage.
 * The plan mock can't see the household, so it takes the first saved ones.
 */
export function readMockSettings(): HouseholdSettings {
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i)
      if (key?.startsWith('peach.mock.settings.')) {
        return {
          ...DEFAULT_SETTINGS,
          ...(JSON.parse(localStorage.getItem(key) ?? '{}') as object)
        }
      }
    }
  } catch {
    // Fall through to the defaults.
  }
  return DEFAULT_SETTINGS
}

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
  random?: () => number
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
  const weekdayMaxOn = (date: string) =>
    settings.maxCookingMinutes[WEEKDAYS[weekdayIndex(date)]] ?? null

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

  const { proteinOf, limitOn, weekdayMaxOn, broken } = ruleChecker({
    recipes,
    settings,
    events,
    ingredients,
    planned
  })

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
    const candidates = mains.filter((recipe) =>
      specialTag !== undefined
        ? recipe.specialTags.some((tag) => sameTag(tag, specialTag))
        : recipe.specialTags.length === 0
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

  const days: PlanDay[] = []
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
                fromFreezer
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
                fromFreezer: []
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
              fromFreezer: []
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
  return days
}

type CandidateOptions = {
  recipes: Recipe[]
  settings: HouseholdSettings
  /** Days planned before the plan, for the gaps. */
  earlier: PlanDay[]
  events?: PlanEvent[]
  ingredients?: Ingredient[]
  /** A main protein ingredient's id, or `none` for recipes without one. */
  protein?: string
}

const collator = new Intl.Collator('sv')

/**
 * Every main recipe for a day of the plan with the rules it would break
 * there, fewest first, then A–Ö (#65). The gaps count the plan's other
 * cooked dinners and the earlier days; leftovers days don't count.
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
    protein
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
  const { proteinOf, limitOn, weekdayMaxOn, broken } = ruleChecker({
    recipes,
    settings,
    events,
    ingredients,
    planned
  })
  const special = events.find((e) => e.date === date && e.kind === 'special')
  const specialTag = special?.kind === 'special' ? special.tag : undefined

  return recipes
    .filter((recipe) => !recipe.isSide)
    .filter((recipe) => {
      if (protein === undefined) return true
      const main = proteinOf.get(recipe.id)
      return protein === 'none' ? !main : main?.ingredientId === protein
    })
    .map((recipe) => {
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
      return {
        recipe,
        rules
      }
    })
    .sort(
      (a, b) =>
        a.rules.length - b.rules.length ||
        collator.compare(a.recipe.name, b.recipe.name)
    )
    .map(({ recipe, rules }) => ({
      recipeId: recipe.id,
      brokenRules: rules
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
    keep?: Map<string, string | NoSuitableOption | null>
  ) =>
    generateDays(plan, {
      recipes: recipes(),
      settings: settings(),
      earlier: earlierThan(plan),
      events: events(),
      meals: meals(),
      ingredients: ingredients(),
      keep
    })

  /**
   * Proposes the given days again in a plan, keeping every other day's
   * recipe, as the backend does when an event changes (#61).
   */
  const repropose = (plan: Plan, dates: string[]): Plan => ({
    ...plan,
    days: generate(
      plan,
      new Map(
        plan.days
          .filter((day) => !dates.includes(day.date))
          .map((day) => [
            day.date,
            day.dinner?.recipeId ?? day.noSuitableOption
          ])
      )
    )
  })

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
      return Response.json({
        active,
        draft
      } satisfies CurrentPlans)
    }

    if (pathname === '/api/v1/plans' && method === 'POST') {
      if (active) {
        return problem(409, 'Conflict', 'A plan is already active.')
      }
      const body = (await request.json()) as PlanPeriod
      const error = invalidPeriod(body, today())
      if (error) return problem(422, 'Unprocessable Entity', error)
      draft = {
        id: `plan-mock-${nextId++}`,
        firstDay: body.firstDay,
        lastDay: body.lastDay,
        status: 'draft',
        days: generate(body)
      }
      return Response.json(draft, {
        status: 201
      })
    }

    // The empty-slot picker (#65): a day's candidates, and placing one.
    const dayMatch = pathname.match(
      /^\/api\/v1\/plans\/([^/]+)\/days\/([^/]+)\/(candidates|dinner)$/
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
        return Response.json(
          rankCandidates(plan.days, date, {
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
            )
          )
        }
        if (plan === draft) draft = placed
        else active = placed
        return Response.json(placed)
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
      if (active) {
        return problem(409, 'Conflict', 'A plan is already active.')
      }
      active = {
        ...draft,
        status: 'active'
      }
      draft = null
      return Response.json(active)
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
