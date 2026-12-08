// PROVISIONAL (#59): an in-memory stand-in for the plan endpoints until the
// backend (#58) serves them. TODO(#58): delete with the provisional api.ts.
// It is loaded only when VITE_MOCK_API=true (see src/api/mocks.ts). Plans
// live for the page's lifetime and reset on reload.
//
// The generator is a simple stand-in for the real one: each day gets a
// random recipe that hasn't been planned within the recipe gap (looking back
// into the active plan too), at the default servings. A day where no recipe
// passes stays empty.
import type { Recipe } from '@/features/recipes/api'
import {
  DEFAULT_SETTINGS,
  type HouseholdSettings
} from '@/features/settings/settings'
import {
  type CurrentPlans,
  MAX_PLAN_DAYS,
  type PlanDay,
  type PlanPeriod
} from './api'
import { daysBetween, daysOf, isDay, periodLength, today } from './dates'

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
  random?: () => number
}

/**
 * Fills each day with a main recipe outside the recipe gap, or leaves it
 * empty. Side recipes are never planned as a dinner by themselves.
 */
export function generateDays(
  period: PlanPeriod,
  { recipes, settings, earlier, random = Math.random }: GenerateOptions
): PlanDay[] {
  const mains = recipes.filter((recipe) => !recipe.isSide)
  const planned = [
    ...earlier
  ]
  return daysOf(period.firstDay, period.lastDay).map((date) => {
    const passing = mains.filter(
      (recipe) =>
        !planned.some(
          (day) =>
            day.dinner?.recipeId === recipe.id &&
            day.date < date &&
            daysBetween(day.date, date) <= settings.recipeGapDays
        )
    )
    const recipe = passing[Math.floor(random() * passing.length)]
    const day: PlanDay = {
      date,
      dinner: recipe
        ? {
            recipeId: recipe.id,
            servings: settings.defaultServings
          }
        : null
    }
    planned.push(day)
    return day
  })
}

type PlanMockOptions = {
  /** The recipe mock's current recipes. */
  recipes: () => Recipe[]
  settings?: () => HouseholdSettings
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
  plans = {
    active: null,
    draft: null
  }
}: PlanMockOptions) {
  let { active, draft } = plans
  let nextId = 1

  return async (request: Request): Promise<Response | undefined> => {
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
          earlier: []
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
}
