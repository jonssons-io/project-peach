// Ingredients, store categories and protein families use the client generated
// from backend/openapi/peach.yaml (#44's and #46's contracts). The hooks below
// are the only thing the UI imports.
import {
  queryOptions,
  useMutation,
  useQueryClient
} from '@tanstack/react-query'
import * as sdk from '@/api/generated/sdk.gen'
import type {
  Ingredient,
  IngredientInput,
  ProteinFamilyInput,
  StoreCategoryInput
} from '@/api/generated/types.gen'
import { isConflict } from '@/api/problem'
import { cachedKeys } from '@/api/stale'

export type {
  BaseUnit,
  FreezerMode,
  Ingredient,
  IngredientInput,
  ProteinFamily,
  ProteinFamilyInput,
  StoreCategory,
  StoreCategoryInput,
  UnusedIngredient
} from '@/api/generated/types.gen'

export async function listIngredients(): Promise<Ingredient[]> {
  const { data } = await sdk.listIngredients({
    throwOnError: true
  })
  return data
}

export async function createIngredient(
  body: IngredientInput
): Promise<Ingredient> {
  const { data } = await sdk.createIngredient({
    body,
    throwOnError: true
  })
  return data
}

export async function updateIngredient(
  ingredientId: string,
  body: IngredientInput
): Promise<Ingredient> {
  const { data } = await sdk.updateIngredient({
    path: {
      ingredientId
    },
    body,
    throwOnError: true
  })
  return data
}

export async function deleteIngredient(ingredientId: string): Promise<void> {
  await sdk.deleteIngredient({
    path: {
      ingredientId
    },
    throwOnError: true
  })
}

export async function listStoreCategories() {
  const { data } = await sdk.listStoreCategories({
    throwOnError: true
  })
  return data
}

export async function createStoreCategory(body: StoreCategoryInput) {
  const { data } = await sdk.createStoreCategory({
    body,
    throwOnError: true
  })
  return data
}

export async function renameStoreCategory(
  storeCategoryId: string,
  body: StoreCategoryInput
) {
  const { data } = await sdk.updateStoreCategory({
    path: {
      storeCategoryId
    },
    body,
    throwOnError: true
  })
  return data
}

export async function listProteinFamilies() {
  const { data } = await sdk.listProteinFamilies({
    throwOnError: true
  })
  return data
}

export async function createProteinFamily(body: ProteinFamilyInput) {
  const { data } = await sdk.createProteinFamily({
    body,
    throwOnError: true
  })
  return data
}

export async function updateProteinFamily(
  proteinFamilyId: string,
  body: ProteinFamilyInput
) {
  const { data } = await sdk.updateProteinFamily({
    path: {
      proteinFamilyId
    },
    body,
    throwOnError: true
  })
  return data
}

export const ingredientsQueryOptions = () =>
  queryOptions({
    queryKey: cachedKeys.ingredients,
    queryFn: listIngredients
  })

export const storeCategoriesQueryOptions = () =>
  queryOptions({
    queryKey: [
      'store-categories'
    ],
    queryFn: listStoreCategories
  })

export const proteinFamiliesQueryOptions = () =>
  queryOptions({
    queryKey: [
      'protein-families'
    ],
    queryFn: listProteinFamilies
  })

/** Creates the ingredient, or updates it when an id is given. */
export function useSaveIngredient() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, input }: { id?: string; input: IngredientInput }) =>
      id ? updateIngredient(id, input) : createIngredient(input),
    // On a 409 too: the name is taken by an ingredient the list lacks.
    onSettled: () =>
      queryClient.invalidateQueries({
        queryKey: ingredientsQueryOptions().queryKey
      })
  })
}

export function useDeleteIngredient() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (ingredient: Ingredient) => deleteIngredient(ingredient.id),
    onSuccess: () =>
      queryClient.invalidateQueries({
        queryKey: ingredientsQueryOptions().queryKey
      })
  })
}

type MoveVariables = {
  ingredient: Ingredient
  storeCategoryId: string
}

/**
 * Moves an ingredient to another store category. The list updates in the
 * same render as the call (so a dropped row lands in its new category at
 * once) and moves back if the save fails.
 */
export function useMoveIngredient() {
  const queryClient = useQueryClient()
  const { queryKey } = ingredientsQueryOptions()
  const setCategory = (ingredientId: string, storeCategoryId: string) =>
    queryClient.setQueryData(queryKey, (old) =>
      old?.map((i) =>
        i.id === ingredientId
          ? {
              ...i,
              storeCategoryId
            }
          : i
      )
    )

  const mutation = useMutation({
    mutationFn: ({ ingredient, storeCategoryId }: MoveVariables) => {
      const { id, unused: _, ...input } = ingredient
      return updateIngredient(id, {
        ...input,
        storeCategoryId
      })
    },
    onError: (_error, { ingredient }) =>
      setCategory(ingredient.id, ingredient.storeCategoryId),
    onSettled: () =>
      queryClient.invalidateQueries({
        queryKey
      })
  })

  const mutate = (variables: MoveVariables) => {
    // Stop a refetch in flight from overwriting the move, keeping the cache.
    void queryClient.cancelQueries(
      {
        queryKey
      },
      {
        revert: false
      }
    )
    setCategory(variables.ingredient.id, variables.storeCategoryId)
    mutation.mutate(variables)
  }

  return {
    ...mutation,
    mutate
  }
}

export function useCreateStoreCategory() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: createStoreCategory,
    // A 409 means another member added it: refetch, so it can be picked.
    onError: (error) => {
      if (isConflict(error)) {
        return queryClient.invalidateQueries({
          queryKey: storeCategoriesQueryOptions().queryKey
        })
      }
    },
    onSuccess: (category) => {
      // Add it right away so the picker can select it before the refetch.
      queryClient.setQueryData(
        storeCategoriesQueryOptions().queryKey,
        (old) => [
          ...(old ?? []),
          category
        ]
      )
      return queryClient.invalidateQueries({
        queryKey: storeCategoriesQueryOptions().queryKey
      })
    }
  })
}

/**
 * Renames a store category. Ingredients point at it by id, so they show the
 * new name as soon as the category list has it.
 */
export function useRenameStoreCategory() {
  const queryClient = useQueryClient()
  const { queryKey } = storeCategoriesQueryOptions()
  return useMutation({
    mutationFn: ({ id, name }: { id: string; name: string }) =>
      renameStoreCategory(id, {
        name
      }),
    onSuccess: (category) =>
      queryClient.setQueryData(queryKey, (old) =>
        old?.map((c) => (c.id === category.id ? category : c))
      ),
    // On a 409 too: the name is taken by a category the list lacks.
    onSettled: () =>
      queryClient.invalidateQueries({
        queryKey
      })
  })
}

/**
 * Creates the protein family, or updates its name and emoji when an id is
 * given. The saved family is put in the cache right away, so the picker
 * shows it before the refetch.
 */
export function useSaveProteinFamily() {
  const queryClient = useQueryClient()
  const { queryKey } = proteinFamiliesQueryOptions()
  return useMutation({
    mutationFn: ({ id, input }: { id?: string; input: ProteinFamilyInput }) =>
      id ? updateProteinFamily(id, input) : createProteinFamily(input),
    // A 409 means another member has a family by that name: refetch, so it
    // can be picked.
    onError: (error) => {
      if (isConflict(error)) {
        return queryClient.invalidateQueries({
          queryKey
        })
      }
    },
    onSuccess: (family) => {
      queryClient.setQueryData(queryKey, (old) => [
        ...(old ?? []).filter((f) => f.id !== family.id),
        family
      ])
      return queryClient.invalidateQueries({
        queryKey
      })
    }
  })
}
