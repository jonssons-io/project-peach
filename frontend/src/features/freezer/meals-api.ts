// Ready-made meals use the client generated from backend/openapi/peach.yaml
// (#56's contract, PR #157). The hooks below are the only thing the UI
// imports.
//
// A recipe that isn't tagged freezable is refused with 422, except on an
// update that keeps the meal's recipe. The backend sets `addedOn`
// (YYYY-MM-DD, Europe/Stockholm) when a meal is created and keeps it on
// update, and sets `plannedFor`; the request bodies don't carry them.
//
// A box the plans will freeze (#70, #71) has `plannedFrom` set: it follows
// its dinner, and updating or removing it is refused with 409 `plannedMeal`.
import {
  queryOptions,
  useMutation,
  useQueryClient
} from '@tanstack/react-query'
import * as sdk from '@/api/generated/sdk.gen'
import type {
  FreezerMeal,
  FreezerMealGroup,
  FreezerMealInput
} from '@/api/generated/types.gen'
import { STASH_REFETCH_MS } from '@/features/freezer/api'
import { currentPlansQueryOptions } from '@/features/plan/api'

export type {
  FreezerMeal,
  FreezerMealGroup,
  FreezerMealInput,
  MealServings
} from '@/api/generated/types.gen'

/** The meals grouped per recipe, groups A–Ö, meals oldest first. */
export async function listFreezerMeals(): Promise<FreezerMealGroup[]> {
  const { data } = await sdk.listFreezerMeals({
    throwOnError: true
  })
  return data
}

export async function createFreezerMeal(
  body: FreezerMealInput
): Promise<FreezerMeal> {
  const { data } = await sdk.createFreezerMeal({
    body,
    throwOnError: true
  })
  return data
}

export async function updateFreezerMeal(
  freezerMealId: string,
  body: FreezerMealInput
): Promise<FreezerMeal> {
  const { data } = await sdk.updateFreezerMeal({
    path: {
      freezerMealId
    },
    body,
    throwOnError: true
  })
  return data
}

export async function deleteFreezerMeal(freezerMealId: string): Promise<void> {
  await sdk.deleteFreezerMeal({
    path: {
      freezerMealId
    },
    throwOnError: true
  })
}

export const freezerMealsQueryOptions = () =>
  queryOptions({
    queryKey: [
      'freezer-meals'
    ],
    queryFn: listFreezerMeals,
    // Boxes a plan reserves leave the list, and an eaten one too, with no
    // request from us (#277). The list is also read again on focus.
    refetchInterval: STASH_REFETCH_MS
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
