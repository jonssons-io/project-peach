// PROVISIONAL (#49): an in-memory stand-in for the recipe endpoints until the
// backend (#48) serves them. TODO(#48): delete with the provisional api.ts.
// It is loaded only when VITE_MOCK_API=true (see src/api/mocks.ts). Data
// lives for the page's lifetime and resets on reload. The seed recipes use
// the ingredient mock's seed ids. The sides (#53) are PROVISIONAL until
// #52 publishes their contract.

import {
  ING_BACON,
  ING_BROCCOLI,
  ING_FLASKFILE,
  ING_GRADDE,
  ING_NOTFARS,
  ING_TORTILLA
} from '@/api/mock-ids'
import type { Ingredient } from '@/features/ingredients/api'
import { isSingleEmoji } from '@/features/ingredients/ProteinFamilyField'
import { type Recipe, type RecipeInput, sideKey } from './api'
import { proteinIngredients, sameTag } from './protein'

export function seedRecipes(): Recipe[] {
  return [
    {
      id: 'rec-flaskfile',
      name: 'Fläskfilé med gräddsås',
      servings: 4,
      cookingMinutes: 40,
      lines: [
        {
          ingredientId: ING_FLASKFILE,
          amount: 600
        },
        {
          ingredientId: ING_GRADDE,
          amount: 300
        },
        {
          ingredientId: ING_BROCCOLI,
          amount: 400
        }
      ],
      instructions:
        'Bryn fläskfilén runt om och låt den bli klar i ugnen på 150 grader.\nKoka upp grädden med stekskyn och smaka av såsen.\nKoka broccolin.',
      sourceUrl: null,
      leftoverFriendly: true,
      freezable: false,
      isSide: false,
      sides: [
        {
          kind: 'recipe',
          recipeId: 'rec-rostad-broccoli'
        }
      ],
      specialTags: [],
      mainProteinIngredientId: ING_FLASKFILE,
      emoji: null
    },
    {
      id: 'rec-wraps',
      name: 'Baconwraps',
      servings: 2,
      cookingMinutes: 20,
      lines: [
        {
          ingredientId: ING_TORTILLA,
          amount: 4
        },
        {
          ingredientId: ING_BACON,
          amount: 140
        }
      ],
      instructions: null,
      sourceUrl: 'https://example.com/baconwraps',
      leftoverFriendly: false,
      freezable: false,
      isSide: false,
      sides: [],
      specialTags: [
        'Fest'
      ],
      mainProteinIngredientId: ING_BACON,
      emoji: '🌯'
    },
    {
      id: 'rec-kottfarssas',
      name: 'Köttfärssås',
      servings: 6,
      cookingMinutes: 45,
      lines: [
        {
          ingredientId: ING_NOTFARS,
          amount: 800
        },
        {
          ingredientId: ING_BACON,
          amount: 140
        },
        {
          ingredientId: ING_GRADDE,
          amount: 100
        }
      ],
      instructions: null,
      sourceUrl: null,
      leftoverFriendly: true,
      freezable: true,
      isSide: false,
      sides: [
        {
          kind: 'ingredient',
          ingredientId: ING_BROCCOLI
        }
      ],
      specialTags: [],
      // Bacon is only for flavour here: the mince is what's spaced.
      mainProteinIngredientId: ING_NOTFARS,
      emoji: '🍝'
    },
    {
      id: 'rec-rostad-broccoli',
      name: 'Ugnsrostad broccoli',
      servings: 4,
      cookingMinutes: 20,
      lines: [
        {
          ingredientId: ING_BROCCOLI,
          amount: 500
        }
      ],
      instructions:
        'Dela broccolin i buketter, ringla över olja och salta.\nRosta i ugnen på 225 grader i 15–20 minuter.',
      sourceUrl: null,
      leftoverFriendly: false,
      freezable: false,
      isSide: true,
      sides: [],
      specialTags: [],
      mainProteinIngredientId: null,
      emoji: null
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

const MAX_TAG_LENGTH = 30

function invalid(
  body: RecipeInput,
  recipes: Recipe[],
  ingredients: Ingredient[] | undefined,
  id?: string
): string | undefined {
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
  if (typeof body.isSide !== 'boolean') return 'isSide is required'
  if (!Array.isArray(body.sides)) return 'sides is required'
  if (body.isSide && body.sides.length > 0) {
    return 'a side cannot have sides'
  }
  const keys = body.sides.map(sideKey)
  if (new Set(keys).size !== keys.length) return 'a side is listed twice'
  for (const side of body.sides) {
    if (side.kind !== 'recipe') continue
    if (side.recipeId === id) return 'a recipe cannot be its own side'
    const sideRecipe = recipes.find((r) => r.id === side.recipeId)
    if (!sideRecipe?.isSide) return 'a side recipe must exist and be a side'
  }
  if (!Array.isArray(body.lines) || body.lines.some((l) => !(l.amount > 0))) {
    return 'every line needs an amount above 0'
  }
  if (
    !Array.isArray(body.specialTags) ||
    body.specialTags.some(
      (tag, i) =>
        typeof tag !== 'string' ||
        !tag.trim() ||
        tag.trim().length > MAX_TAG_LENGTH ||
        body.specialTags.findIndex((other) => sameTag(other, tag)) !== i
    )
  ) {
    return `specialTags must be distinct, non-empty and at most ${MAX_TAG_LENGTH} characters`
  }
  if (body.emoji !== null && !isSingleEmoji(body.emoji ?? '')) {
    return 'emoji must be one emoji, or null'
  }
  // Without the ingredient list (in tests), the main protein isn't checked.
  if (!ingredients) return undefined
  const proteins = proteinIngredients(
    body.lines.map((line) => line.ingredientId),
    ingredients
  )
  const main = body.mainProteinIngredientId ?? null
  if (proteins.length === 0 && main !== null) {
    return 'mainProteinIngredientId must be null when no ingredient is a protein'
  }
  if (proteins.length > 0 && !proteins.some((p) => p.id === main)) {
    return 'mainProteinIngredientId must be one of the protein ingredients'
  }
  return undefined
}

/**
 * Assumed: a recipe that is deleted, or becomes a main, is taken off every
 * other recipe's sides.
 */
function removeAsSide(recipes: Recipe[], id: string) {
  for (const recipe of recipes) {
    recipe.sides = recipe.sides.filter(
      (side) => side.kind !== 'recipe' || side.recipeId !== id
    )
  }
}

/**
 * Answers the recipe requests from memory. Returns undefined for any other
 * request, so the caller can pass it on.
 */
export function createRecipeMockHandler(
  recipes: Recipe[] = seedRecipes(),
  /** The ingredients' current list, to check the main protein against. */
  getIngredients?: () => Ingredient[]
) {
  let nextId = 1

  return async (request: Request): Promise<Response | undefined> => {
    const { pathname } = new URL(request.url)
    const method = request.method.toUpperCase()

    if (pathname === '/api/v1/recipes') {
      if (method === 'GET') return Response.json(recipes)
      if (method === 'POST') {
        const body = (await request.json()) as RecipeInput
        const error = invalid(body, recipes, getIngredients?.())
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
      removeAsSide(recipes, id)
      return new Response(null, {
        status: 204
      })
    }
    if (method === 'PUT') {
      const body = (await request.json()) as RecipeInput
      const error = invalid(body, recipes, getIngredients?.(), id)
      if (error) return problem(422, 'Unprocessable Entity', error)
      const recipe = {
        ...body,
        id
      }
      recipes[index] = recipe
      if (!recipe.isSide) removeAsSide(recipes, id)
      return Response.json(recipe)
    }
    return undefined
  }
}
