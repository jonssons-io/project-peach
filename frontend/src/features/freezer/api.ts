// Freezer packs use the client generated from backend/openapi/peach.yaml
// (#54's contract, PR #130). The hooks below are the only thing the UI
// imports.
//
// An ingredient that can't be frozen is refused with 422. The backend sets
// `addedOn` (YYYY-MM-DD, Europe/Stockholm) when a pack is created and keeps
// it on update; the request bodies don't carry it. It stays a string: the
// hey-api config doesn't convert dates.
import {
  type QueryClient,
  queryOptions,
  useMutation,
  useQueryClient
} from '@tanstack/react-query'
import * as sdk from '@/api/generated/sdk.gen'
import type {
  FreezerPack,
  FreezerPackGroup,
  FreezerPackInput
} from '@/api/generated/types.gen'

export type {
  FreezerPack,
  FreezerPackGroup,
  FreezerPackInput,
  PackSize
} from '@/api/generated/types.gen'

/**
 * How often the plan, the packs and the boxes are read again while the page
 * is open: the backend's pass changes them about once a minute with no
 * request from us (#277). They are also read again when the window gets focus.
 */
export const STASH_REFETCH_MS = 60_000

/** The packs grouped per ingredient, groups A–Ö, packs oldest first. */
export async function listFreezerPacks(): Promise<FreezerPackGroup[]> {
  const { data } = await sdk.listFreezerPacks({
    throwOnError: true
  })
  return data
}

export async function createFreezerPack(
  body: FreezerPackInput
): Promise<FreezerPack> {
  const { data } = await sdk.createFreezerPack({
    body,
    throwOnError: true
  })
  return data
}

export async function updateFreezerPack(
  freezerPackId: string,
  body: FreezerPackInput
): Promise<FreezerPack> {
  const { data } = await sdk.updateFreezerPack({
    path: {
      freezerPackId
    },
    body,
    throwOnError: true
  })
  return data
}

export async function deleteFreezerPack(freezerPackId: string): Promise<void> {
  await sdk.deleteFreezerPack({
    path: {
      freezerPackId
    },
    throwOnError: true
  })
}

export const freezerPacksQueryOptions = () =>
  queryOptions({
    queryKey: [
      'freezer-packs'
    ],
    queryFn: listFreezerPacks,
    // What a plan holds changes in the background, with no request from us
    // (#277). The list is also read again on focus.
    refetchInterval: STASH_REFETCH_MS
  })

/**
 * Re-reads the stash, and the plans: the planner assigns packs to the
 * dinners (#69), so a pack change can change them. The plans' key is
 * written out to avoid importing the plan feature here.
 */
function refreshAfterPackChange(queryClient: QueryClient) {
  return Promise.all([
    queryClient.invalidateQueries({
      queryKey: freezerPacksQueryOptions().queryKey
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
