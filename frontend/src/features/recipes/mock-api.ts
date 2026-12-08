// PROVISIONAL (#49): an in-memory stand-in for the recipe endpoints until the
// backend (#48) serves them. TODO(#48): delete with the provisional api.ts.
// It is loaded only when VITE_MOCK_API=true (see src/api/mocks.ts). Data
// lives for the page's lifetime and resets on reload. The seed recipes use
// the ingredient mock's seed ids.
import type { Recipe, RecipeInput } from './api'

export function seedRecipes(): Recipe[] {
  return [
    {
      id: 'rec-flaskfile',
      name: 'Fläskfilé med gräddsås',
      servings: 4,
      cookingMinutes: 40,
      lines: [
        {
          ingredientId: 'ing-flaskfile',
          amount: 600
        },
        {
          ingredientId: 'ing-gradde',
          amount: 300
        },
        {
          ingredientId: 'ing-broccoli',
          amount: 400
        }
      ],
      instructions:
        'Bryn fläskfilén runt om och låt den bli klar i ugnen på 150 grader.\nKoka upp grädden med stekskyn och smaka av såsen.\nKoka broccolin.',
      sourceUrl: null,
      leftoverFriendly: true,
      freezable: false
    },
    {
      id: 'rec-wraps',
      name: 'Baconwraps',
      servings: 2,
      cookingMinutes: 20,
      lines: [
        {
          ingredientId: 'ing-tortilla',
          amount: 4
        },
        {
          ingredientId: 'ing-bacon',
          amount: 140
        }
      ],
      instructions: null,
      sourceUrl: 'https://example.com/baconwraps',
      leftoverFriendly: false,
      freezable: false
    },
    {
      id: 'rec-kottfarssas',
      name: 'Köttfärssås',
      servings: 6,
      cookingMinutes: 45,
      lines: [
        {
          ingredientId: 'ing-notfars',
          amount: 800
        },
        {
          ingredientId: 'ing-bacon',
          amount: 140
        },
        {
          ingredientId: 'ing-gradde',
          amount: 100
        }
      ],
      instructions: null,
      sourceUrl: null,
      leftoverFriendly: true,
      freezable: true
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

function invalid(body: RecipeInput): string | undefined {
  if (!body.name?.trim()) return 'name is required'
  if (!Number.isInteger(body.servings) || body.servings < 1) {
    return 'servings must be a positive whole number'
  }
  if (!Number.isInteger(body.cookingMinutes) || body.cookingMinutes < 1) {
    return 'cookingMinutes must be a positive whole number'
  }
  if (
    typeof body.leftoverFriendly !== 'boolean' ||
    typeof body.freezable !== 'boolean'
  ) {
    return 'leftoverFriendly and freezable are required'
  }
  if (!Array.isArray(body.lines) || body.lines.some((l) => !(l.amount > 0))) {
    return 'every line needs an amount above 0'
  }
  return undefined
}

/**
 * Answers the recipe requests from memory. Returns undefined for any other
 * request, so the caller can pass it on.
 */
export function createRecipeMockHandler(recipes: Recipe[] = seedRecipes()) {
  let nextId = 1

  return async (request: Request): Promise<Response | undefined> => {
    const { pathname } = new URL(request.url)
    const method = request.method.toUpperCase()

    if (pathname === '/api/v1/recipes') {
      if (method === 'GET') return Response.json(recipes)
      if (method === 'POST') {
        const body = (await request.json()) as RecipeInput
        const error = invalid(body)
        if (error) return problem(422, 'Unprocessable Entity', error)
        const recipe = {
          ...body,
          id: `rec-mock-${nextId++}`
        }
        recipes.push(recipe)
        return Response.json(recipe, {
          status: 201
        })
      }
    }

    const match = pathname.match(/^\/api\/v1\/recipes\/([^/]+)$/)
    if (!match) return undefined
    const id = decodeURIComponent(match[1])
    const index = recipes.findIndex((r) => r.id === id)
    if (index === -1) return problem(404, 'Not Found', 'Recipe not found.')

    if (method === 'GET') return Response.json(recipes[index])
    if (method === 'DELETE') {
      recipes.splice(index, 1)
      return new Response(null, {
        status: 204
      })
    }
    if (method === 'PUT') {
      const body = (await request.json()) as RecipeInput
      const error = invalid(body)
      if (error) return problem(422, 'Unprocessable Entity', error)
      const recipe = {
        ...body,
        id
      }
      recipes[index] = recipe
      return Response.json(recipe)
    }
    return undefined
  }
}
