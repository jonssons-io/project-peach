// An in-memory stand-in for the ready-made meal endpoints (#56's contract,
// PR #157). The backend serves them, but the dev mock keeps them so the plan
// and event mocks can read and reserve meals from the same list (#61, #71).
// It is loaded only when VITE_MOCK_API=true (see src/api/mocks.ts). Data
// lives for the page's lifetime and resets on reload. The seed meals use the
// recipe mock's seed ids.
// TODO: delete with the mocks once the backend serves everything.
import { ProblemCode } from '@/api/generated/types.gen'
import {
  MEAL_KOTTFARSSAS_1,
  MEAL_KOTTFARSSAS_2,
  MEAL_KOTTFARSSAS_3,
  REC_KOTTFARSSAS
} from '@/api/mock-ids'
import type { Recipe } from '@/features/recipes/api'
import { daysAgoIso, todayIso } from './labels'
import type {
  FreezerMeal,
  FreezerMealGroup,
  FreezerMealInput
} from './meals-api'

export function seedMeals(today = new Date()): FreezerMeal[] {
  return [
    {
      id: MEAL_KOTTFARSSAS_1,
      recipeId: REC_KOTTFARSSAS,
      servings: 2,
      addedOn: daysAgoIso(21, today),
      plannedFor: null,
      plannedFrom: null
    },
    {
      id: MEAL_KOTTFARSSAS_2,
      recipeId: REC_KOTTFARSSAS,
      servings: 2,
      addedOn: daysAgoIso(21, today),
      plannedFor: null,
      plannedFrom: null
    },
    {
      id: MEAL_KOTTFARSSAS_3,
      recipeId: REC_KOTTFARSSAS,
      servings: 4,
      addedOn: daysAgoIso(5, today),
      plannedFor: null,
      plannedFrom: null
    }
  ]
}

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

/** The contract's range of servings (`MealServings`). */
const MAX_SERVINGS = 50

/** The 422 for servings outside the contract's range, or undefined. */
function invalidServings(servings: number): Response | undefined {
  if (!Number.isInteger(servings) || servings < 1 || servings > MAX_SERVINGS) {
    return problem(
      422,
      'Unprocessable Entity',
      `servings must be a whole number from 1 to ${MAX_SERVINGS}`
    )
  }
  return undefined
}

/** The 422 the backend gives for a body it can't accept, or undefined. */
function invalid(
  body: FreezerMealInput,
  recipes: Recipe[]
): Response | undefined {
  const recipe = recipes.find((r) => r.id === body.recipeId)
  if (!recipe) {
    return problem(
      422,
      'Unprocessable Entity',
      "recipeId is not one of the household's recipes."
    )
  }
  if (!recipe.freezable) {
    return problem(
      422,
      'Unprocessable Entity',
      `${recipe.name} isn't tagged freezable.`
    )
  }
  return invalidServings(body.servings)
}

const collator = new Intl.Collator('sv')

/**
 * Meals grouped per recipe, like the backend: groups by recipe name A–Ö,
 * each group oldest first (meals added the same day in the order they were
 * added; the sort is stable and `meals` is in that order).
 */
function group(meals: FreezerMeal[], recipes: Recipe[]): FreezerMealGroup[] {
  const groups = new Map<string, FreezerMeal[]>()
  for (const meal of meals) {
    groups.set(meal.recipeId, [
      ...(groups.get(meal.recipeId) ?? []),
      meal
    ])
  }
  const name = (id: string) => recipes.find((r) => r.id === id)?.name ?? ''
  return [
    ...groups
  ]
    .map(([recipeId, list]) => ({
      recipeId,
      meals: list.sort((a, b) => a.addedOn.localeCompare(b.addedOn))
    }))
    .sort((a, b) => collator.compare(name(a.recipeId), name(b.recipeId)))
}

type MealMockOptions = {
  /**
   * The day an event reserved the meal for, or null (#61). Defaults to
   * none reserved.
   */
  plannedFor?: (mealId: string) => string | null
  /**
   * The boxes the plans will freeze (#71), listed with the others. They
   * follow their dinners, so they can't be edited or removed here.
   */
  planned?: () => FreezerMeal[]
  /**
   * Whether a day of the active plan from today on holds the box (#20):
   * it is deducted, so it isn't listed and comes back when the day lets go.
   */
  held?: (mealId: string) => boolean
}

/**
 * Answers the ready-made meal requests from memory. `recipes` reads the
 * recipe mock's current list, to refuse recipes that aren't freezable.
 * Returns undefined for any other request, so the caller can pass it on.
 */
export function createFreezerMealMockHandler(
  recipes: () => Recipe[],
  meals: FreezerMeal[] = seedMeals(),
  {
    plannedFor = () => null,
    planned = () => [],
    held = () => false
  }: MealMockOptions = {}
) {
  // A box reserved for a day that has passed is eaten: out of the list, and
  // it answers 404 (#20). The past day keeps its `fromFreezer`.
  const eaten = (meal: FreezerMeal) => {
    const day = plannedFor(meal.id)
    return day !== null && day < todayIso()
  }
  const listed = (meal: FreezerMeal) => !held(meal.id) && !eaten(meal)

  const withPlan = (meal: FreezerMeal): FreezerMeal => ({
    ...meal,
    plannedFor: plannedFor(meal.id)
  })

  const handle = async (request: Request): Promise<Response | undefined> => {
    const { pathname } = new URL(request.url)
    const method = request.method.toUpperCase()

    if (pathname === '/api/v1/freezer-meals') {
      if (method === 'GET') {
        return Response.json(
          group(
            [
              ...meals,
              ...planned()
            ]
              .map(withPlan)
              .filter(listed),
            recipes()
          )
        )
      }
      if (method === 'POST') {
        const body = (await request.json()) as FreezerMealInput
        const error = invalid(body, recipes())
        if (error) return error
        const meal = {
          recipeId: body.recipeId,
          servings: body.servings,
          id: crypto.randomUUID(),
          addedOn: todayIso(),
          plannedFor: null,
          plannedFrom: null
        }
        meals.push(meal)
        return Response.json(meal, {
          status: 201
        })
      }
    }

    const match = pathname.match(/^\/api\/v1\/freezer-meals\/([^/]+)$/)
    if (match) {
      const id = decodeURIComponent(match[1])
      const index = meals.findIndex((m) => m.id === id)
      if (index === -1 && planned().some((m) => m.id === id)) {
        return problem(
          409,
          'Conflict',
          'A box a plan will freeze follows its dinner.',
          ProblemCode.PLANNED_MEAL
        )
      }
      if (index === -1 || eaten(meals[index]))
        return problem(404, 'Not Found', `No freezer meal ${id}`)
      // A box a day has reserved, by an event or the planner (#240), can't
      // be changed or removed until the day lets go of it.
      if (plannedFor(id)) {
        return problem(
          409,
          'Conflict',
          'A day has reserved this meal. Change the day first.',
          ProblemCode.MEAL_RESERVED
        )
      }
      if (method === 'DELETE') {
        meals.splice(index, 1)
        return new Response(null, {
          status: 204
        })
      }
      if (method === 'PUT') {
        const body = (await request.json()) as FreezerMealInput
        // An edited meal may keep a recipe that's no longer freezable.
        const unchanged = body.recipeId === meals[index].recipeId
        const error = unchanged
          ? invalidServings(body.servings)
          : invalid(body, recipes())
        if (error) return error
        // The date it was added stays as it was.
        const meal = {
          ...meals[index],
          recipeId: body.recipeId,
          servings: body.servings
        }
        meals[index] = meal
        return Response.json(withPlan(meal))
      }
    }

    return undefined
  }

  return Object.assign(handle, {
    /**
     * The meals as they are now, with the ones the plans will freeze (#71),
     * for the planner and the events.
     */
    meals: () => [
      ...meals,
      ...planned()
    ]
  })
}
