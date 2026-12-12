// Ingredients and store categories use the client generated from
// backend/openapi/peach.yaml (#44's contract).
//
// PROVISIONAL (#47): protein families and an ingredient's `isProtein` and
// `proteinFamilyId` aren't in the contract yet (#46 publishes them). They are
// hand-written here, following the contract's conventions. TODO(#46, #126): once
// that contract is merged, regenerate the client, drop the `ProteinFields`
// extension and replace the protein family types and calls with the
// generated ones. The hooks below are the only thing the UI imports.
import {
  queryOptions,
  useMutation,
  useQueryClient
} from '@tanstack/react-query'
import { client } from '@/api/generated/client.gen'
import * as sdk from '@/api/generated/sdk.gen'
import type {
  Ingredient as ContractIngredient,
  StoreCategoryInput
} from '@/api/generated/types.gen'
import { isConflict } from '@/api/problem'

export type {
  BaseUnit,
  FreezerMode,
  StoreCategory,
  StoreCategoryInput
} from '@/api/generated/types.gen'

/**
 * A household's group of proteins, e.g. Fläsk for bacon and pork tenderloin.
 * The planner spaces dinners by family, and the emoji is the default for
 * every recipe whose main protein is in it.
 */
export type ProteinFamily = {
  id: string
  name: string
  /** A single emoji, e.g. 🐷. */
  emoji: string
}

export type ProteinFamilyInput = Omit<ProteinFamily, 'id'>

/** TODO(#46, #126): the ingredient fields #46's contract will add. */
type ProteinFields = {
  /** A protein the planner spaces out, e.g. bacon. */
  isProtein: boolean
  /** Required when `isProtein`, otherwise null. */
  proteinFamilyId: string | null
}

export type Ingredient = ContractIngredient & ProteinFields

/** The body of create and update: every field except `id`. */
export type IngredientInput = Omit<Ingredient, 'id'>

// TODO(#46, #126): until the contract has the protein fields, the generated
// responses don't declare them. The mock returns them; the backend ignores
// them on write and leaves them out on read until #46.
const withProteinFields = (ingredient: ContractIngredient) =>
  ingredient as Ingredient

export async function listIngredients(): Promise<Ingredient[]> {
  const { data } = await sdk.listIngredients({
    throwOnError: true
  })
  return data.map(withProteinFields)
}

export async function createIngredient(
  body: IngredientInput
): Promise<Ingredient> {
  const { data } = await sdk.createIngredient({
    body,
    throwOnError: true
  })
  return withProteinFields(data)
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
  return withProteinFields(data)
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

// --- Provisional protein family calls (TODO(#46, #126)) ---------------------------

const bearer = [
  {
    scheme: 'bearer',
    type: 'http'
  }
] as const

const jsonHeaders = {
  'Content-Type': 'application/json'
}

export async function listProteinFamilies(): Promise<ProteinFamily[]> {
  const { data } = await client.get<
    {
      200: ProteinFamily[]
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/protein-families',
    throwOnError: true
  })
  return data
}

export async function createProteinFamily(
  body: ProteinFamilyInput
): Promise<ProteinFamily> {
  const { data } = await client.post<
    {
      201: ProteinFamily
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/protein-families',
    body,
    headers: jsonHeaders,
    throwOnError: true
  })
  return data
}

export async function updateProteinFamily(
  proteinFamilyId: string,
  body: ProteinFamilyInput
): Promise<ProteinFamily> {
  const { data } = await client.put<
    {
      200: ProteinFamily
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/protein-families/{proteinFamilyId}',
    path: {
      proteinFamilyId
    },
    body,
    headers: jsonHeaders,
    throwOnError: true
  })
  return data
}

export const ingredientsQueryOptions = () =>
  queryOptions({
    queryKey: [
      'ingredients'
    ],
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
      const { id, ...input } = ingredient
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
