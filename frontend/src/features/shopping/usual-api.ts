// Usual items (#35, #243) use the client generated from
// backend/openapi/peach.yaml (#242's contract). A usual item is a name and
// an optional store category and unit, no amount. Ticking one onto a list is an
// ordinary extra item (`add` in api.ts); the list's item doesn't refer back.
//
// Offline: the phone makes the id (a UUID), so a usual item added offline
// can be changed or removed before it is sent. Changes are queued like the
// shopping changes (see `usualItemChanges`).
import { queryOptions, useQuery } from '@tanstack/react-query'
import { defineChangeQueue, useAddChange, useShown } from '@/api/change-queue'
import * as sdk from '@/api/generated/sdk.gen'
import type { UsualItem, UsualItemInput } from '@/api/generated/types.gen'
import { problemStatus } from '@/api/problem'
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
    // An item that is already gone is what the change asked for.
    await sdk
      .deleteUsualItem({
        path: {
          usualItemId: op.id
        },
        throwOnError: true
      })
      .catch((error: unknown) => {
        if (problemStatus(error) !== 404) throw error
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

/**
 * Changes to the usual items. They work offline: queued on the phone, sent
 * in order when there is a signal, and shown on top of the server's items
 * until then (src/api/change-queue.ts). A change the server turns down (a 409
 * for a name another member just took, a 404 for an item someone removed) is
 * dropped and the user is told (#314).
 */
export const usualItemChanges = defineChangeQueue<UsualOp, void, UsualItem[]>({
  key: [
    'usual-items',
    'change'
  ],
  lane: 'usual-items',
  send: sendUsualOp,
  apply: applyUsualOp,
  data: usualItemsQueryOptions().queryKey,
  rejected: () => 'shopping.usual.changeDropped'
})

/** Changes a usual item. Works offline: see above. */
export function useUsualOp() {
  return {
    mutate: useAddChange(usualItemChanges)
  }
}

/** The household's usual items, A–Ö, with changes not yet sent applied. */
export function useUsualItems() {
  const query = useQuery(usualItemsQueryOptions())
  const shown = useShown(usualItemChanges, query.data ?? [])
  return {
    query,
    items: query.data ? sortUsualItems(shown) : []
  }
}
