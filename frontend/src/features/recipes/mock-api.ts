// An in-memory stand-in for the recipe endpoints, following the generated
// contract. It is loaded only when VITE_MOCK_API=true (see src/api/mocks.ts),
// so the plan and the freezer can be tried without a backend. Data lives for
// the page's lifetime and resets on reload. Ids are UUIDs, as from the real
// API; the seed recipes use the named ones in src/api/mock-ids.ts.

import type { ProblemCode } from '@/api/generated/types.gen'
import {
  ING_BACON,
  ING_BROCCOLI,
  ING_FLASKFILE,
  ING_GRADDE,
  ING_NOTFARS,
  ING_TORTILLA,
  REC_FLASKFILE,
  REC_KOTTFARSSAS,
  REC_ROSTAD_BROCCOLI,
  REC_WRAPS
} from '@/api/mock-ids'
import type { Ingredient } from '@/features/ingredients/api'
import { sameName } from '@/features/ingredients/labels'
import { isSingleEmoji } from '@/features/ingredients/ProteinFamilyField'
import {
  type PreferredSide,
  RECIPE_LIMITS,
  type Recipe,
  type RecipeInput,
  sideKey
} from './api'
import { proteinIngredients, sameTag } from './protein'
import { sameSide } from './sides'

export function seedRecipes(): Recipe[] {
  return [
    {
      unused: false,
      id: REC_FLASKFILE,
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
      favourite: false,
      sides: [
        {
          kind: 'recipe',
          recipeId: REC_ROSTAD_BROCCOLI,
          always: true,
          servings: null
        }
      ],
      specialTags: [],
      mainProteinIngredientId: ING_FLASKFILE,
      emoji: null
    },
    {
      unused: false,
      id: REC_WRAPS,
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
      favourite: false,
      sides: [],
      specialTags: [
        'Fest'
      ],
      mainProteinIngredientId: ING_BACON,
      emoji: '🌯'
    },
    {
      unused: false,
      id: REC_KOTTFARSSAS,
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
      favourite: false,
      sides: [
        {
          kind: 'ingredient',
          ingredientId: ING_BROCCOLI,
          always: true,
          amount: 600
        }
      ],
      specialTags: [],
      // Bacon is only for flavour here: the mince is what's spaced.
      mainProteinIngredientId: ING_NOTFARS,
      emoji: '🍝'
    },
    {
      unused: false,
      id: REC_ROSTAD_BROCCOLI,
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
      favourite: false,
      sides: [],
      specialTags: [],
      mainProteinIngredientId: null,
      emoji: null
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
      code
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

/**
 * The body's sides as they're saved. TEMPORARY in the contract (#337): a side
 * without `always`, as an older app sends it, keeps what the recipe has for
 * it, and a new one becomes varied.
 */
function sidesToSave(
  body: RecipeInput,
  saved: PreferredSide[]
): PreferredSide[] {
  return body.sides.map((side) => {
    const before = saved.find((s) => sameSide(s, side))
    if (side.always === undefined && before) return before
    const always = side.always ?? false
    return side.kind === 'ingredient'
      ? {
          ...side,
          always,
          amount: side.amount ?? null
        }
      : {
          ...side,
          always,
          servings: side.servings ?? null
        }
  })
}

function invalid(
  body: RecipeInput,
  recipes: Recipe[],
  ingredients: Ingredient[] | undefined,
  id?: string
): string | undefined {
  if (!body.name?.trim()) return 'name is required'
  if (body.name.trim().length > RECIPE_LIMITS.name) return 'name is too long'
  if ((body.instructions?.trim().length ?? 0) > RECIPE_LIMITS.instructions) {
    return 'instructions is too long'
  }
  if ((body.sourceUrl?.trim().length ?? 0) > RECIPE_LIMITS.sourceUrl) {
    return 'sourceUrl is too long'
  }
  if (!Number.isInteger(body.servings) || body.servings < 1) {
    return 'servings must be a positive whole number'
  }
  if (!Number.isInteger(body.cookingMinutes) || body.cookingMinutes < 0) {
    return 'cookingMinutes must be a whole number from 0'
  }
  if (
    typeof body.leftoverFriendly !== 'boolean' ||
    typeof body.freezable !== 'boolean'
  ) {
    return 'leftoverFriendly and freezable are required'
  }
  if (typeof body.isSide !== 'boolean') return 'isSide is required'
  if (
    ![
      'undefined',
      'boolean'
    ].includes(typeof body.favourite)
  ) {
    return 'favourite must be true or false'
  }
  if (!Array.isArray(body.sides)) return 'sides is required'
  if (body.sides.length > RECIPE_LIMITS.sides) return 'too many sides'
  if (body.isSide && body.sides.length > 0) {
    return 'a side cannot have sides'
  }
  const keys = body.sides.map(sideKey)
  if (new Set(keys).size !== keys.length) return 'a side is listed twice'
  const saved = recipes.find((r) => r.id === id)?.sides ?? []
  for (const [index, side] of sidesToSave(body, saved).entries()) {
    if (side.kind === 'ingredient') {
      // TEMPORARY in the contract (#337): none is fine for a side the recipe
      // already has without an amount, and for one from an older app.
      const before = saved.find((s) => sameSide(s, side))
      const older = body.sides[index].always === undefined
      const without = before?.kind === 'ingredient' && before.amount === null
      if (side.amount === null && (older || without)) continue
      if (side.amount === null || side.amount <= 0 || side.amount > 100_000) {
        return 'an ingredient side needs an amount above 0'
      }
      continue
    }
    if (
      side.servings !== null &&
      (!Number.isInteger(side.servings) ||
        side.servings < 1 ||
        side.servings > 20)
    ) {
      return 'a side recipe’s servings must be 1–20, or null for the main’s'
    }
    if (side.recipeId === id) return 'a recipe cannot be its own side'
    const sideRecipe = recipes.find((r) => r.id === side.recipeId)
    if (!sideRecipe?.isSide) return 'a side recipe must exist and be a side'
  }
  if (!Array.isArray(body.lines) || body.lines.some((l) => !(l.amount > 0))) {
    return 'every line needs an amount above 0'
  }
  if (
    !Array.isArray(body.specialTags) ||
    body.specialTags.length > RECIPE_LIMITS.specialTags ||
    body.specialTags.some(
      (tag, i) =>
        typeof tag !== 'string' ||
        !tag.trim() ||
        tag.trim().length > MAX_TAG_LENGTH ||
        body.specialTags.findIndex((other) => sameTag(other, tag)) !== i
    )
  ) {
    return `specialTags must be at most ${RECIPE_LIMITS.specialTags}, distinct, non-empty and at most ${MAX_TAG_LENGTH} characters`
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
  getIngredients?: () => Ingredient[],
  {
    inUse = () => false
  }: {
    /**
     * Whether something still uses the recipe, so removing it answers 409
     * `inUse`: ready-made meals of it in the freezer (#157).
     */
    inUse?: (recipeId: string) => boolean
  } = {}
) {
  // Names are unique in the household, compared like the real API.
  const duplicate = (body: RecipeInput, id?: string) =>
    recipes.some((r) => r.id !== id && sameName(r.name, body.name.trim()))
  const duplicateProblem = () =>
    problem(
      409,
      'Conflict',
      'A recipe with that name already exists.',
      'duplicateName'
    )

  return async (request: Request): Promise<Response | undefined> => {
    const { pathname } = new URL(request.url)
    const method = request.method.toUpperCase()

    if (pathname === '/api/v1/recipes') {
      if (method === 'GET') return Response.json(recipes)
      if (method === 'POST') {
        const body = (await request.json()) as RecipeInput
        const error = invalid(body, recipes, getIngredients?.())
        if (error) return problem(422, 'Unprocessable Entity', error)
        if (duplicate(body)) return duplicateProblem()
        const recipe = {
          ...body,
          favourite: body.favourite ?? false,
          sides: sidesToSave(body, []),
          id: crypto.randomUUID(),
          unused: false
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
      if (inUse(id)) {
        return problem(
          409,
          'Conflict',
          'Ready-made meals of the recipe are in the freezer.',
          'inUse'
        )
      }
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
      if (duplicate(body, id)) return duplicateProblem()
      const recipe = {
        ...body,
        // Left out, the saved value is kept (#328).
        favourite: body.favourite ?? recipes[index].favourite,
        sides: sidesToSave(body, recipes[index].sides),
        id,
        unused: false
      }
      recipes[index] = recipe
      if (!recipe.isSide) removeAsSide(recipes, id)
      return Response.json(recipe)
    }
    return undefined
  }
}
