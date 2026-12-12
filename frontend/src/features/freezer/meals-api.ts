// PROVISIONAL (#57): the ready-made meal endpoints aren't in
// backend/openapi/peach.yaml yet (#56 publishes them). These hand-written
// types and calls follow the contract's conventions from #90 (kebab-case
// plural paths under /api/v1, camelCase JSON, bearer auth, ProblemDetails
// errors) and mirror the freezer packs (#55). TODO(#56): once the contract
// is merged, regenerate the client and replace this file's types and request
// functions with the generated ones; the hooks below are the only thing the
// UI imports.
//
// The shape assumed here:
//   GET    /api/v1/freezer-meals            -> FreezerMealGroup[]
//   POST   /api/v1/freezer-meals            FreezerMealInput -> 201 FreezerMeal
//   PUT    /api/v1/freezer-meals/{mealId}   FreezerMealInput -> FreezerMeal
//   DELETE /api/v1/freezer-meals/{mealId}   -> 204
// A recipe that isn't tagged freezable is refused with 422. The server sets
// `addedOn` when a meal is created; the request bodies don't carry it.
// PROVISIONAL (#61): `plannedFor` is assumed too, see the comment on #56.
// PROVISIONAL (#71): the list also holds the boxes the plans will freeze
// (`plannedFrom`), one per dinner whose extra servings go to the freezer.
// They can't be edited or removed (409).
import {
  queryOptions,
  useMutation,
  useQueryClient
} from '@tanstack/react-query'
import { client } from '@/api/generated/client.gen'
import { currentPlansQueryOptions } from '@/features/plan/api'

/**
 * A cooked recipe in the freezer: one box or bag of `servings` portions.
 * Several can exist for the same recipe.
 */
export type FreezerMeal = {
  id: string
  recipeId: string
  /** How many servings it holds, a whole number ≥ 1. */
  servings: number
  /**
   * The day it was added in the app, as YYYY-MM-DD. Set by the server, so
   * the planner can use older meals first. Editing a meal keeps it.
   */
  addedOn: string
  /**
   * The day a "need leftovers" event (#61) reserved it for, as YYYY-MM-DD,
   * or null when it's free. Set by the server; another day can't take it.
   */
  plannedFor: string | null
  /**
   * The plan day that cooks and freezes it, as YYYY-MM-DD, while it's only
   * planned: a dinner whose extra servings go to the freezer (#71). Null
   * once it's in the freezer. A planned box can be reserved by a Rester
   * condition on a later day, but not edited or removed: it follows its
   * dinner. PROVISIONAL (#71): assumed, see the comment on #70.
   */
  plannedFrom: string | null
}

/** The body of create and update. The server sets the other fields. */
export type FreezerMealInput = Pick<FreezerMeal, 'recipeId' | 'servings'>

/** A recipe's meals, oldest first, as the endpoint groups them. */
export type FreezerMealGroup = {
  recipeId: string
  meals: FreezerMeal[]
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

export async function listFreezerMeals(): Promise<FreezerMealGroup[]> {
  const { data } = await client.get<
    {
      200: FreezerMealGroup[]
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/freezer-meals',
    throwOnError: true
  })
  return data
}

export async function createFreezerMeal(
  body: FreezerMealInput
): Promise<FreezerMeal> {
  const { data } = await client.post<
    {
      201: FreezerMeal
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/freezer-meals',
    body,
    headers: jsonHeaders,
    throwOnError: true
  })
  return data
}

export async function updateFreezerMeal(
  mealId: string,
  body: FreezerMealInput
): Promise<FreezerMeal> {
  const { data } = await client.put<
    {
      200: FreezerMeal
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/freezer-meals/{mealId}',
    path: {
      mealId
    },
    body,
    headers: jsonHeaders,
    throwOnError: true
  })
  return data
}

export async function deleteFreezerMeal(mealId: string): Promise<void> {
  await client.delete<
    {
      204: undefined
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/freezer-meals/{mealId}',
    path: {
      mealId
    },
    throwOnError: true
  })
}

export const freezerMealsQueryOptions = () =>
  queryOptions({
    queryKey: [
      'freezer-meals'
    ],
    queryFn: listFreezerMeals
  })

type SaveVariables =
  | {
      /** Adds `count` identical meals. */
      id?: undefined
      input: FreezerMealInput
      count: number
    }
  | {
      /** Updates this one meal. */
      id: string
      input: FreezerMealInput
      count?: undefined
    }

/**
 * Adds `count` identical meals, or updates one meal when an id is given.
 * The contract creates one meal per call, so several are several calls.
 */
export function useSaveFreezerMeal() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (variables: SaveVariables) => {
      if (variables.id !== undefined) {
        return [
          await updateFreezerMeal(variables.id, variables.input)
        ]
      }
      return Promise.all(
        Array.from(
          {
            length: variables.count
          },
          () => createFreezerMeal(variables.input)
        )
      )
    },
    // Refetch even when only some of several meals were added. A planned
    // meal's servings are its leftovers day's, so the plan is refetched too.
    onSettled: () =>
      Promise.all([
        queryClient.invalidateQueries({
          queryKey: freezerMealsQueryOptions().queryKey
        }),
        queryClient.invalidateQueries({
          queryKey: currentPlansQueryOptions().queryKey
        })
      ])
  })
}

export function useDeleteFreezerMeal() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (meal: FreezerMeal) => deleteFreezerMeal(meal.id),
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({
          queryKey: freezerMealsQueryOptions().queryKey
        }),
        queryClient.invalidateQueries({
          queryKey: currentPlansQueryOptions().queryKey
        })
      ])
  })
}
