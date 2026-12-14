// Usual items (#35, #243) use the client generated from
// backend/openapi/peach.yaml (#242's contract). A usual item is a name and
// an optional store category and unit, no amount. Ticking one onto a list is an
// ordinary extra item (`add` in api.ts); the list's item doesn't refer back.
//
// Offline: the phone makes the id (a UUID), so a usual item added offline
// can be changed or removed before it is sent. Changes are queued like the
// shopping changes, and shown on top of the server's list until sent.
import {
  type MutationOptions,
  type QueryClient,
  queryOptions,
  useMutation,
  useMutationState,
  useQuery
} from '@tanstack/react-query'
import * as sdk from '@/api/generated/sdk.gen'
import type { UsualItem, UsualItemInput } from '@/api/generated/types.gen'
import { OFFLINE_MAX_AGE_MS } from './api'

export type {
  UsualItem,
  UsualItemInput
} from '@/api/generated/types.gen'

const collator = new Intl.Collator('sv')

/** Case-insensitive name match, the way the backend sees duplicates. */
export function sameUsualName(a: string, b: string): boolean {
  return a.trim().toLocaleLowerCase('sv') === b.trim().toLocaleLowerCase('sv')
}

export function sortUsualItems(items: UsualItem[]): UsualItem[] {
  return [
    ...items
  ].sort((a, b) => collator.compare(a.name, b.name))
}

export async function listUsualItems(): Promise<UsualItem[]> {
  const { data } = await sdk.listUsualItems({
    throwOnError: true
  })
  return data
}

export const usualItemsQueryOptions = () =>
  queryOptions({
    queryKey: [
      'usual-items'
    ],
    queryFn: listUsualItems,
    // Kept on the phone for offline use, like the shopping lists.
    gcTime: OFFLINE_MAX_AGE_MS
  })

/** A change to the usual items, as the UI makes it and queues it offline. */
export type UsualOp =
  | {
      type: 'create'
      item: UsualItem
    }
  | {
      type: 'update'
      id: string
      input: UsualItemInput
    }
  | {
      type: 'delete'
      id: string
    }

/** Sends one change to the server. */
export async function sendUsualOp(op: UsualOp): Promise<void> {
  if (op.type === 'create') {
    await sdk.createUsualItem({
      body: op.item,
      throwOnError: true
    })
  } else if (op.type === 'update') {
    await sdk.updateUsualItem({
      path: {
        usualItemId: op.id
      },
      body: op.input,
      throwOnError: true
    })
  } else {
    await sdk.deleteUsualItem({
      path: {
        usualItemId: op.id
      },
      throwOnError: true
    })
  }
}

/** The items after one change. Mirrors the backend's rules. */
export function applyUsualOp(items: UsualItem[], op: UsualOp): UsualItem[] {
  switch (op.type) {
    case 'create':
      // The same id again (a change sent twice) changes nothing.
      return items.some((item) => item.id === op.item.id)
        ? items
        : [
            ...items,
            op.item
          ]
    case 'update':
      return items.map((item) =>
        item.id === op.id
          ? {
              ...item,
              ...op.input
            }
          : item
      )
    case 'delete':
      return items.filter((item) => item.id !== op.id)
  }
}

export function applyUsualOps(items: UsualItem[], ops: UsualOp[]): UsualItem[] {
  return sortUsualItems(ops.reduce(applyUsualOp, items))
}

export const USUAL_OP_KEY = [
  'usual-items',
  'change'
] as const

/**
 * Registered on the query client so a change saved while offline can still
 * be sent after a reload. One at a time, in the order they were made.
 */
export function registerUsualItemMutations(queryClient: QueryClient) {
  queryClient.setMutationDefaults(USUAL_OP_KEY, {
    mutationFn: sendUsualOp,
    scope: {
      id: 'usual-items'
    },
    // Errors from the server (a 409 for a name another member just took)
    // aren't retried; the list is read again instead.
    retry: (failureCount, error) =>
      failureCount < 5 &&
      !(typeof error === 'object' && error !== null && 'status' in error),
    onSettled: () =>
      queryClient.invalidateQueries({
        queryKey: usualItemsQueryOptions().queryKey
      })
  } satisfies MutationOptions<void, Error, UsualOp>)
}

/** Changes a usual item. Works offline: see above. */
export function useUsualOp() {
  return useMutation<void, Error, UsualOp>({
    mutationKey: USUAL_OP_KEY
  })
}

/** The household's usual items, A–Ö, with changes not yet sent applied. */
export function useUsualItems() {
  const query = useQuery(usualItemsQueryOptions())
  const pending = useMutationState({
    filters: {
      mutationKey: USUAL_OP_KEY,
      status: 'pending'
    },
    select: (mutation) => mutation.state.variables as UsualOp
  })
  return {
    query,
    items: query.data ? applyUsualOps(query.data, pending) : []
  }
}
