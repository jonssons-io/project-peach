// Recipes use the client generated from backend/openapi/peach.yaml (#48's
// contract, with #50's tags, main protein and emoji and #52's sides). The
// query options and hooks below are the only thing the UI imports.
import {
  queryOptions,
  useMutation,
  useQueryClient
} from '@tanstack/react-query'
import * as sdk from '@/api/generated/sdk.gen'
import type {
  IngredientLineDraft,
  PreferredSide,
  Recipe,
  RecipeDraft,
  RecipeInput
} from '@/api/generated/types.gen'
import { isConflict } from '@/api/problem'

export type {
  BaseUnitAmount,
  Emoji,
  IngredientLineDraft,
  IngredientSide,
  PreferredSide,
  Recipe,
  RecipeDraft,
  RecipeInput,
  RecipeLine,
  RecipeSide,
  SpecialTag
} from '@/api/generated/types.gen'

/** The contract's limits on a recipe (`RecipeInput`). */
export const RECIPE_LIMITS = {
  name: 100,
  instructions: 10_000,
  sourceUrl: 2000,
  specialTags: 20,
  sides: 50
} as const

/** Tells two sides apart, e.g. as a React key. */
export function sideKey(side: PreferredSide): string {
  return side.kind === 'ingredient'
    ? `ingredient:${side.ingredientId}`
    : `recipe:${side.recipeId}`
}

export async function listRecipes(): Promise<Recipe[]> {
  const { data } = await sdk.listRecipes({
    throwOnError: true
  })
  return data
}

export async function getRecipe(recipeId: string): Promise<Recipe> {
  const { data } = await sdk.getRecipe({
    path: {
      recipeId
    },
    throwOnError: true
  })
  return data
}

export async function createRecipe(body: RecipeInput): Promise<Recipe> {
  const { data } = await sdk.createRecipe({
    body,
    throwOnError: true
  })
  return data
}

export async function updateRecipe(
  recipeId: string,
  body: RecipeInput
): Promise<Recipe> {
  const { data } = await sdk.updateRecipe({
    path: {
      recipeId
    },
    body,
    throwOnError: true
  })
  return data
}

/**
 * Reads a recipe page into a draft to review (#249). Nothing is saved: the
 * reviewed draft is saved with createRecipe. The backend gives up after about
 * 15 s; `signal` lets the caller abort sooner.
 */
export async function importRecipe(
  url: string,
  signal?: AbortSignal
): Promise<RecipeDraft> {
  const { data } = await sdk.importRecipe({
    body: {
      url
    },
    signal,
    throwOnError: true
  })
  return data
}

/**
 * Reads pasted ingredient lines (one per line) into the same line shape as an
 * import. Built by #248; until then the backend answers 501.
 */
export async function parseIngredientLines(
  text: string
): Promise<IngredientLineDraft[]> {
  const { data } = await sdk.parseIngredientLines({
    body: {
      text
    },
    throwOnError: true
  })
  return data
}

export async function deleteRecipe(recipeId: string): Promise<void> {
  await sdk.deleteRecipe({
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
    },
    onError: (error) => {
      // A duplicate name: another member added it meanwhile. With the list
      // re-read, the form's own check names it too.
      if (isConflict(error)) {
        return queryClient.invalidateQueries({
          queryKey: recipesQueryOptions().queryKey
        })
      }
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
      return Promise.all([
        // Every recipe: those that had it as a side no longer do.
        queryClient.invalidateQueries({
          queryKey: recipesQueryOptions().queryKey
        }),
        // Days from today on that had the recipe become unplanned (#159),
        // and their ingredients leave the shopping lists. The keys are
        // written out to avoid importing the plan and shopping features.
        queryClient.invalidateQueries({
          queryKey: [
            'plans'
          ]
        }),
        queryClient.invalidateQueries({
          queryKey: [
            'shopping-lists'
          ]
        }),
        // The days give their packs and boxes back, and the recipe's eaten
        // boxes go with it (#277).
        queryClient.invalidateQueries({
          queryKey: [
            'freezer-packs'
          ]
        }),
        queryClient.invalidateQueries({
          queryKey: [
            'freezer-meals'
          ]
        })
      ])
    }
  })
}
