// PROVISIONAL (#55): the freezer pack endpoints aren't in
// backend/openapi/peach.yaml yet (#54 publishes them). These hand-written
// types and calls follow the contract's conventions from #90 (kebab-case
// plural paths under /api/v1, camelCase JSON, bearer auth, ProblemDetails
// errors). Once #54's contract is merged, regenerate the client and replace
// this file's types and request functions with the generated ones; the hooks
// below are the only thing the UI imports.
//
// The shape assumed here:
//   GET    /api/v1/freezer-packs            -> FreezerStashGroup[]
//   POST   /api/v1/freezer-packs            FreezerPackInput -> 201 FreezerPack
//   PUT    /api/v1/freezer-packs/{packId}   FreezerPackInput -> FreezerPack
//   DELETE /api/v1/freezer-packs/{packId}   -> 204
// An ingredient that can't be frozen is refused with 422. The server sets
// `addedOn` when a pack is created; the request bodies don't carry it.
import {
  type QueryClient,
  queryOptions,
  useMutation,
  useQueryClient
} from '@tanstack/react-query'
import { client } from '@/api/generated/client.gen'

/** One pack in the freezer. Several can exist for the same ingredient. */
export type FreezerPack = {
  id: string
  ingredientId: string
  /** How much the pack holds, in the ingredient's base unit. */
  size: number
  /**
   * The day it was added in the app, as YYYY-MM-DD. Set by the server, never
   * entered by hand: packs aren't dated in the freezer, so this is only for
   * the planner to use older packs first. Editing a pack keeps it.
   */
  addedOn: string
}

/** The body of create and update. `addedOn` is set by the server. */
export type FreezerPackInput = Pick<FreezerPack, 'ingredientId' | 'size'>

/** An ingredient's packs, oldest first, as the stash endpoint groups them. */
export type FreezerStashGroup = {
  ingredientId: string
  packs: FreezerPack[]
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

export async function listFreezerStash(): Promise<FreezerStashGroup[]> {
  const { data } = await client.get<
    {
      200: FreezerStashGroup[]
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/freezer-packs',
    throwOnError: true
  })
  return data
}

export async function createFreezerPack(
  body: FreezerPackInput
): Promise<FreezerPack> {
  const { data } = await client.post<
    {
      201: FreezerPack
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/freezer-packs',
    body,
    headers: jsonHeaders,
    throwOnError: true
  })
  return data
}

export async function updateFreezerPack(
  packId: string,
  body: FreezerPackInput
): Promise<FreezerPack> {
  const { data } = await client.put<
    {
      200: FreezerPack
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/freezer-packs/{packId}',
    path: {
      packId
    },
    body,
    headers: jsonHeaders,
    throwOnError: true
  })
  return data
}

export async function deleteFreezerPack(packId: string): Promise<void> {
  await client.delete<
    {
      204: undefined
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/freezer-packs/{packId}',
    path: {
      packId
    },
    throwOnError: true
  })
}

export const freezerStashQueryOptions = () =>
  queryOptions({
    queryKey: [
      'freezer-packs'
    ],
    queryFn: listFreezerStash
  })

/**
 * Re-reads the stash, and the plans: the planner assigns packs to the
 * dinners (#69), so a pack change can change them. The plans' key is
 * written out to avoid importing the plan feature here.
 */
function refreshAfterPackChange(queryClient: QueryClient) {
  return Promise.all([
    queryClient.invalidateQueries({
      queryKey: freezerStashQueryOptions().queryKey
    }),
    queryClient.invalidateQueries({
      queryKey: [
        'plans'
      ]
    })
  ])
}

type SaveVariables =
  | {
      /** Adds `count` identical packs. */
      id?: undefined
      input: FreezerPackInput
      count: number
    }
  | {
      /** Updates this one pack. */
      id: string
      input: FreezerPackInput
      count?: undefined
    }

/**
 * Adds `count` identical packs, or updates one pack when an id is given.
 * The contract creates one pack per call, so several packs are several
 * calls.
 */
export function useSaveFreezerPack() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (variables: SaveVariables) => {
      if (variables.id !== undefined) {
        return [
          await updateFreezerPack(variables.id, variables.input)
        ]
      }
      return Promise.all(
        Array.from(
          {
            length: variables.count
          },
          () => createFreezerPack(variables.input)
        )
      )
    },
    // Refetch even when only some of several packs were added.
    onSettled: () => refreshAfterPackChange(queryClient)
  })
}

export function useDeleteFreezerPack() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (pack: FreezerPack) => deleteFreezerPack(pack.id),
    onSuccess: () => refreshAfterPackChange(queryClient)
  })
}
