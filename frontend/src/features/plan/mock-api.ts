// PROVISIONAL (#59): an in-memory stand-in for the plan endpoints until the
// backend (#58) serves them. TODO(#58): delete with the provisional api.ts.
// It is loaded only when VITE_MOCK_API=true (see src/api/mocks.ts). Plans
// live for the page's lifetime and reset on reload.
//
// The generator is a simple stand-in for the real one: each day gets a
// random recipe that hasn't been planned within the recipe gap and passes
// the day's events (#61), at the default servings or the event's. A day
// where no recipe passes stays empty.
import type { FreezerMeal } from '@/features/freezer/meals-api'
import type { Recipe } from '@/features/recipes/api'
import { sameTag } from '@/features/recipes/protein'
import {
  DEFAULT_SETTINGS,
  type HouseholdSettings
} from '@/features/settings/settings'
import {
  type CurrentPlans,
  MAX_PLAN_DAYS,
  type Plan,
  type PlanDay,
  type PlanPeriod
} from './api'
import { daysBetween, daysOf, isDay, periodLength, today } from './dates'
import type { PlanEvent, PlanEventKind } from './events-api'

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
  /**
   * Recipes to keep, by date (null keeps an empty day). Days not listed
   * get a new proposal; a leftovers or no-dinner day is never kept.
   */
  keep?: Map<string, string | null>
  random?: () => number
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
  const planned: {
    date: string
    recipeId: string
  }[] = [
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
      recipeId &&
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

  const pick = (date: string): string | null => {
    const special = eventsOn(date).find((e) => e.kind === 'special')
    const limit = eventsOn(date).find((e) => e.kind === 'limitedTime')
    const passing = mains.filter(
      (recipe) =>
        (special?.kind === 'special'
          ? recipe.specialTags.some((tag) => sameTag(tag, special.tag))
          : recipe.specialTags.length === 0) &&
        (limit?.kind !== 'limitedTime' ||
          recipe.cookingMinutes <= limit.maxMinutes) &&
        !planned.some(
          (p) =>
            p.recipeId === recipe.id &&
            p.date !== date &&
            Math.abs(daysBetween(p.date, date)) <= settings.recipeGapDays
        )
    )
    const recipe = passing[Math.floor(random() * passing.length)]
    if (!recipe) return null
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
        dinner: null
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
            : null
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
            : null
      })
      continue
    }
    const recipeId = keep.has(date) ? (keep.get(date) ?? null) : pick(date)
    days.push({
      date,
      dinner: recipeId
        ? {
            recipeId,
            servings: servingsOn(date),
            leftoversOf: null,
            fromFreezer: []
          }
        : null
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

type PlanMockOptions = {
  /** The recipe mock's current recipes. */
  recipes: () => Recipe[]
  settings?: () => HouseholdSettings
  /** The event mock's current events (#61). */
  events?: () => PlanEvent[]
  /** The freezer's current ready-made meals, for leftovers from it. */
  meals?: () => FreezerMeal[]
  /** Plans to start with, e.g. in tests. */
  plans?: CurrentPlans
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
  plans = {
    active: null,
    draft: null
  }
}: PlanMockOptions) {
  let { active, draft } = plans
  let nextId = 1

  /**
   * Proposes the given days again in a plan, keeping every other day's
   * recipe, as the backend does when an event changes (#61).
   */
  const repropose = (plan: Plan, dates: string[]): Plan => ({
    ...plan,
    days: generateDays(plan, {
      recipes: recipes(),
      settings: settings(),
      earlier: [],
      events: events(),
      meals: meals(),
      keep: new Map(
        plan.days
          .filter((day) => !dates.includes(day.date))
          .map((day) => [
            day.date,
            day.dinner?.recipeId ?? null
          ])
      )
    })
  })

  const handle = async (request: Request): Promise<Response | undefined> => {
    const { pathname } = new URL(request.url)
    const method = request.method.toUpperCase()

    // An active plan is current until its last day has passed.
    if (active && active.lastDay < today()) active = null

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
        days: generateDays(body, {
          recipes: recipes(),
          settings: settings(),
          earlier: [],
          events: events(),
          meals: meals()
        })
      }
      return Response.json(draft, {
        status: 201
      })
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
