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
  PreferredSide,
  Recipe,
  RecipeInput
} from '@/api/generated/types.gen'
import { isConflict } from '@/api/problem'

export type {
  Emoji,
  IngredientSide,
  PreferredSide,
  Recipe,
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
        })
      ])
    }
  })
}
