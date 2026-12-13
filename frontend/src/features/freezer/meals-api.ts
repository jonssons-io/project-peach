// Ready-made meals use the client generated from backend/openapi/peach.yaml
// (#56's contract, PR #157). The hooks below are the only thing the UI
// imports.
//
// A recipe that isn't tagged freezable is refused with 422, except on an
// update that keeps the meal's recipe. The backend sets `addedOn`
// (YYYY-MM-DD, Europe/Stockholm) when a meal is created and keeps it on
// update, and sets `plannedFor`; the request bodies don't carry them.
//
// TODO(#70): `plannedFrom` (#71's planned boxes) isn't in the contract yet,
// so `FreezerMeal` and `FreezerMealGroup` below extend the generated types
// by hand. Once #70's contract has the field, regenerate and re-export the
// generated types as they are.
import {
  queryOptions,
  useMutation,
  useQueryClient
} from '@tanstack/react-query'
import * as sdk from '@/api/generated/sdk.gen'
import type {
  FreezerMealInput,
  FreezerMeal as GeneratedFreezerMeal,
  FreezerMealGroup as GeneratedFreezerMealGroup
} from '@/api/generated/types.gen'
import { currentPlansQueryOptions } from '@/features/plan/api'

export type { FreezerMealInput, MealServings } from '@/api/generated/types.gen'

/**
 * A cooked recipe in the freezer: one box or bag of `servings` portions.
 * Several can exist for the same recipe.
 */
export type FreezerMeal = GeneratedFreezerMeal & {
  /**
   * The plan day that cooks and freezes it, as YYYY-MM-DD, while it's only
   * planned: a dinner whose extra servings go to the freezer (#71). Null
   * once it's in the freezer. A planned box can be reserved by a Rester
   * condition on a later day, but not edited or removed (409): it follows
   * its dinner. TODO(#70): assumed, see the Ask on #70. The backend doesn't
   * send it yet, so `listFreezerMeals` fills in null.
   */
  plannedFrom: string | null
}

/** A recipe's meals, oldest first, as the endpoint groups them. */
export type FreezerMealGroup = Omit<GeneratedFreezerMealGroup, 'meals'> & {
  meals: FreezerMeal[]
}

/** TODO(#70): drop once the contract has `plannedFrom`. */
function withPlannedFrom(
  meal: GeneratedFreezerMeal & {
    plannedFrom?: string | null
  }
): FreezerMeal {
  return {
    ...meal,
    plannedFrom: meal.plannedFrom ?? null
  }
}

/** The meals grouped per recipe, groups A–Ö, meals oldest first. */
export async function listFreezerMeals(): Promise<FreezerMealGroup[]> {
  const { data } = await sdk.listFreezerMeals({
    throwOnError: true
  })
  return data.map((group) => ({
    ...group,
    meals: group.meals.map(withPlannedFrom)
  }))
}

export async function createFreezerMeal(
  body: FreezerMealInput
): Promise<FreezerMeal> {
  const { data } = await sdk.createFreezerMeal({
    body,
    throwOnError: true
  })
  return withPlannedFrom(data)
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
  return withPlannedFrom(data)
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
