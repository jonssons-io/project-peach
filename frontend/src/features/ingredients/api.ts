// PROVISIONAL (#45, #47): the ingredient, store category and protein family
// endpoints aren't in backend/openapi/peach.yaml yet (#44 and #46 publish
// them). These hand-written
// types and calls follow the contract's conventions from #90 (kebab-case
// plural paths under /api/v1, camelCase JSON, bearer auth, ProblemDetails
// errors). Once #44's and #46's contracts are merged, regenerate the client and replace
// this file's types and request functions with the generated ones; the hooks
// below are the only thing the UI imports.
import {
  queryOptions,
  useMutation,
  useQueryClient
} from '@tanstack/react-query'
import { client } from '@/api/generated/client.gen'

/** The unit an ingredient is measured in everywhere in the app. */
export type BaseUnit = 'g' | 'ml' | 'pieces'

/**
 * How a freezable ingredient comes out of the freezer: a whole pack is
 * thawed whole (pork tenderloin), loose is taken as needed (tortillas).
 */
export type FreezerMode = 'wholePack' | 'loose'

/** A household's own store aisle grouping, e.g. "Chark" or "Mejeri". */
export type StoreCategory = {
  id: string
  name: string
}

export type StoreCategoryInput = {
  name: string
}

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

export type Ingredient = {
  id: string
  name: string
  storeCategoryId: string
  baseUnit: BaseUnit
  /** Fresh or perishable: bought close to when it's cooked. */
  fresh: boolean
  canBeFrozen: boolean
  /** Set when `canBeFrozen`, otherwise null. */
  freezerMode: FreezerMode | null
  /**
   * When to take it out of the freezer, with a reminder: 1–7 days before
   * cooking, 0 for the morning of the same day, or null when it needs no
   * thawing ahead. Null unless `canBeFrozen`.
   */
  thawDaysAhead: number | null
  /** A protein the planner spaces out, e.g. bacon. */
  isProtein: boolean
  /** Required when `isProtein`, otherwise null. */
  proteinFamilyId: string | null
}

/** The body of create and update: every field except `id`. */
export type IngredientInput = Omit<Ingredient, 'id'>

const bearer = [
  {
    scheme: 'bearer',
    type: 'http'
  }
] as const

const jsonHeaders = {
  'Content-Type': 'application/json'
}

export async function listIngredients(): Promise<Ingredient[]> {
  const { data } = await client.get<
    {
      200: Ingredient[]
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/ingredients',
    throwOnError: true
  })
  return data
}

export async function createIngredient(
  body: IngredientInput
): Promise<Ingredient> {
  const { data } = await client.post<
    {
      201: Ingredient
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/ingredients',
    body,
    headers: jsonHeaders,
    throwOnError: true
  })
  return data
}

export async function updateIngredient(
  ingredientId: string,
  body: IngredientInput
): Promise<Ingredient> {
  const { data } = await client.put<
    {
      200: Ingredient
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/ingredients/{ingredientId}',
    path: {
      ingredientId
    },
    body,
    headers: jsonHeaders,
    throwOnError: true
  })
  return data
}

export async function deleteIngredient(ingredientId: string): Promise<void> {
  await client.delete<
    {
      204: undefined
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/ingredients/{ingredientId}',
    path: {
      ingredientId
    },
    throwOnError: true
  })
}

export async function listStoreCategories(): Promise<StoreCategory[]> {
  const { data } = await client.get<
    {
      200: StoreCategory[]
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/store-categories',
    throwOnError: true
  })
  return data
}

export async function createStoreCategory(
  body: StoreCategoryInput
): Promise<StoreCategory> {
  const { data } = await client.post<
    {
      201: StoreCategory
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/store-categories',
    body,
    headers: jsonHeaders,
    throwOnError: true
  })
  return data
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
    onSuccess: () =>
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
