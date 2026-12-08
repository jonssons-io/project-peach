// PROVISIONAL (#49): the recipe endpoints aren't in backend/openapi/peach.yaml
// yet (#48 publishes them). These hand-written types and calls follow the
// contract's conventions from #90 (kebab-case plural paths under /api/v1,
// camelCase JSON, bearer auth, ProblemDetails errors), like ingredients did
// in #45. TODO(#48): once the contract is merged, regenerate the client and
// replace this file's types and request functions with the generated ones;
// the query options and hooks below are the only thing the UI imports.
import {
  queryOptions,
  useMutation,
  useQueryClient
} from '@tanstack/react-query'
import { client } from '@/api/generated/client.gen'

/**
 * One ingredient in a recipe, with the amount for the whole recipe (at its
 * base servings), in the ingredient's base unit.
 */
export type RecipeLine = {
  ingredientId: string
  amount: number
}

/**
 * A side the recipe is served with: a plain ingredient (broccoli) or a
 * side recipe (coleslaw). PROVISIONAL (#53): the shape
 * is assumed until #52 publishes the contract.
 */
export type PreferredSide =
  | {
      kind: 'ingredient'
      ingredientId: string
    }
  | {
      kind: 'recipe'
      recipeId: string
    }

export type Recipe = {
  id: string
  name: string
  /** How many servings the amounts are for. */
  servings: number
  cookingMinutes: number
  lines: RecipeLine[]
  /** How to cook it, as free text. */
  instructions: string | null
  /** Where the recipe came from, an http(s) link. */
  sourceUrl: string | null
  /**
   * Good eaten again the next day, so the planner can follow it with a
   * leftover day. A tag from #10, added early (#49).
   */
  leftoverFriendly: boolean
  /**
   * Keeps in the freezer once cooked, so it can be cooked double and the
   * rest frozen. A tag from #10, added early (#49).
   */
  freezable: boolean
  /**
   * A side (coleslaw) rather than a main: it's served with a main, picked
   * from the main's sides, and never planned as a dinner of its own. A
   * side has no sides (#53).
   */
  isSide: boolean
  /**
   * A main's preferred sides, in no order; always empty for a side. The
   * planner adds one of them, preferring one that reuses an ingredient
   * already on the plan's shopping list (#53).
   */
  sides: PreferredSide[]
  /**
   * The household's own tags, e.g. "Fest" or "Kräftskiva". A special event
   * day takes only recipes with its tag, and the planner never puts a
   * tagged recipe on an ordinary day. PROVISIONAL (#51): assumed shape, see
   * the comment on #50.
   */
  specialTags: string[]
  /**
   * The ingredient (one of `lines`, marked as a protein) the planner spaces
   * the recipe by. Required when the recipe has several protein
   * ingredients, the only one when it has one, and null when it has none.
   * PROVISIONAL (#51).
   */
  mainProteinIngredientId: string | null
  /**
   * One emoji that stands for the recipe instead of its main protein
   * family's, or null to use the family's. PROVISIONAL (#51).
   */
  emoji: string | null
}

/** The body of create and update: every field except `id`. */
export type RecipeInput = Omit<Recipe, 'id'>

/** Tells two sides apart, e.g. as a React key. */
export function sideKey(side: PreferredSide): string {
  return side.kind === 'ingredient'
    ? `ingredient:${side.ingredientId}`
    : `recipe:${side.recipeId}`
}

const bearer = [
  {
    scheme: 'bearer',
    type: 'http'
  }
] as const

const jsonHeaders = {
  'Content-Type': 'application/json'
}

export async function listRecipes(): Promise<Recipe[]> {
  const { data } = await client.get<
    {
      200: Recipe[]
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/recipes',
    throwOnError: true
  })
  return data
}

export async function getRecipe(recipeId: string): Promise<Recipe> {
  const { data } = await client.get<
    {
      200: Recipe
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/recipes/{recipeId}',
    path: {
      recipeId
    },
    throwOnError: true
  })
  return data
}

export async function createRecipe(body: RecipeInput): Promise<Recipe> {
  const { data } = await client.post<
    {
      201: Recipe
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/recipes',
    body,
    headers: jsonHeaders,
    throwOnError: true
  })
  return data
}

export async function updateRecipe(
  recipeId: string,
  body: RecipeInput
): Promise<Recipe> {
  const { data } = await client.put<
    {
      200: Recipe
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/recipes/{recipeId}',
    path: {
      recipeId
    },
    body,
    headers: jsonHeaders,
    throwOnError: true
  })
  return data
}

export async function deleteRecipe(recipeId: string): Promise<void> {
  await client.delete<
    {
      204: undefined
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/recipes/{recipeId}',
    path: {
      recipeId
    },
    throwOnError: true
  })
}

export const recipesQueryOptions = () =>
  queryOptions({
    queryKey: [
      'recipes'
    ],
    queryFn: listRecipes
  })

export const recipeQueryOptions = (recipeId: string) =>
  queryOptions({
    queryKey: [
      'recipes',
      recipeId
    ],
    queryFn: () => getRecipe(recipeId)
  })

/** Creates the recipe, or updates it when an id is given. */
export function useSaveRecipe() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, input }: { id?: string; input: RecipeInput }) =>
      id ? updateRecipe(id, input) : createRecipe(input),
    onSuccess: (recipe) => {
      queryClient.setQueryData(recipeQueryOptions(recipe.id).queryKey, recipe)
      // The list, and every recipe's own query.
      return queryClient.invalidateQueries({
        queryKey: recipesQueryOptions().queryKey
      })
    }
  })
}

export function useDeleteRecipe() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (recipe: Recipe) => deleteRecipe(recipe.id),
    onSuccess: (_data, recipe) => {
      queryClient.removeQueries({
        queryKey: recipeQueryOptions(recipe.id).queryKey
      })
      // Every recipe: those that had it as a side no longer do.
      return queryClient.invalidateQueries({
        queryKey: recipesQueryOptions().queryKey
      })
    }
  })
}
