// PROVISIONAL (#57): an in-memory stand-in for the ready-made meal endpoints
// until the backend (#56) serves them. TODO(#56): delete with the
// provisional meals-api.ts. It is loaded only when VITE_MOCK_API=true (see
// src/api/mocks.ts). Data lives for the page's lifetime and resets on
// reload. The seed meals use the recipe mock's seed ids.
import { REC_KOTTFARSSAS } from '@/api/mock-ids'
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
      id: 'meal-kottfarssas-1',
      recipeId: REC_KOTTFARSSAS,
      servings: 2,
      addedOn: daysAgoIso(21, today),
      plannedFor: null,
      plannedFrom: null
    },
    {
      id: 'meal-kottfarssas-2',
      recipeId: REC_KOTTFARSSAS,
      servings: 2,
      addedOn: daysAgoIso(21, today),
      plannedFor: null,
      plannedFrom: null
    },
    {
      id: 'meal-kottfarssas-3',
      recipeId: REC_KOTTFARSSAS,
      servings: 4,
      addedOn: daysAgoIso(5, today),
      plannedFor: null,
      plannedFrom: null
    }
  ]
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

/** The 422 the backend gives for a body it can't accept, or undefined. */
function invalid(
  body: FreezerMealInput,
  recipes: Recipe[]
): Response | undefined {
  const recipe = recipes.find((r) => r.id === body.recipeId)
  if (!recipe) {
    return problem(422, 'Unprocessable Entity', 'Unknown recipe')
  }
  if (!recipe.freezable) {
    return problem(
      422,
      'Unprocessable Entity',
      `${recipe.name} isn't freezable`
    )
  }
  if (!Number.isInteger(body.servings) || body.servings < 1) {
    return problem(422, 'Unprocessable Entity', 'servings must be at least 1')
  }
  return undefined
}

/** Meals grouped per recipe, each group oldest first. */
function group(meals: FreezerMeal[]): FreezerMealGroup[] {
  const groups = new Map<string, FreezerMeal[]>()
  for (const meal of meals) {
    groups.set(meal.recipeId, [
      ...(groups.get(meal.recipeId) ?? []),
      meal
    ])
  }
  return [
    ...groups
  ].map(([recipeId, list]) => ({
    recipeId,
    meals: list.sort((a, b) => a.addedOn.localeCompare(b.addedOn))
  }))
}

type MealMockOptions = {
  /**
   * The day an event reserved the meal for, or null (#61). Defaults to
   * none reserved.
   */
  plannedFor?: (mealId: string) => string | null
  /** Called with a changed or removed meal's id, to re-propose its day. */
  onChange?: (mealId: string) => void
  /**
   * The boxes the plans will freeze (#71), listed with the others. They
   * follow their dinners, so they can't be edited or removed here.
   */
  planned?: () => FreezerMeal[]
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
    onChange = () => {},
    planned = () => []
  }: MealMockOptions = {}
) {
  let nextId = 1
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
            ].map(withPlan)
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
          id: `meal-mock-${nextId++}`,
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
          'A box a plan will freeze follows its dinner.'
        )
      }
      if (index === -1) return problem(404, 'Not Found', `No meal ${id}`)
      if (method === 'DELETE') {
        meals.splice(index, 1)
        onChange(id)
        return new Response(null, {
          status: 204
        })
      }
      if (method === 'PUT') {
        const body = (await request.json()) as FreezerMealInput
        // An edited meal may keep a recipe that's no longer freezable.
        const unchanged = body.recipeId === meals[index].recipeId
        const error = unchanged
          ? Number.isInteger(body.servings) && body.servings >= 1
            ? undefined
            : problem(
                422,
                'Unprocessable Entity',
                'servings must be at least 1'
              )
          : invalid(body, recipes())
        if (error) return error
        // The date it was added stays as it was.
        const meal = {
          ...meals[index],
          recipeId: body.recipeId,
          servings: body.servings
        }
        meals[index] = meal
        onChange(id)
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
