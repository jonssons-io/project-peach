// The shopping lists use the client generated from backend/openapi/peach.yaml
// (#76, #286). What the contract doesn't have yet stays hand-written here and
// is marked with its ticket:
// - #167: the shared basket (`stillShopping`, `Shopper`, `FinishResult`, and
//   Handla klart with a body). Until it is published, finish sends no body
//   and the queued ticks are kept (see `useFinishShop`).
// Those parts are answered by the mock with VITE_MOCK_API=true (src/api/mocks.ts).
// What each change does is in ops.ts. Setting a status or an amount sets it
// rather than toggling, so a change made offline can be sent again later
// without undoing itself. The last write wins. An unknown list or item is
// 404.
import {
  MutationObserver,
  type MutationOptions,
  type QueryClient,
  queryOptions,
  useMutation,
  useMutationState,
  useQueryClient
} from '@tanstack/react-query'
import { client } from '@/api/generated/client.gen'
import * as sdk from '@/api/generated/sdk.gen'
import type {
  ShoppingItem as ApiShoppingItem,
  ShoppingList as ApiShoppingList,
  ExtraItemInput,
  ShoppingItemStatus
} from '@/api/generated/types.gen'
import { applyOp, applyOps } from './ops'

export type { ExtraItemInput } from '@/api/generated/types.gen'
export {
  ShoppingItemStatus,
  ShoppingListKind
} from '@/api/generated/types.gen'

/**
 * A row on a list. A `previouslyBought` row holds fresh goods bought before
 * for a dinner that has since moved to this list's week (or that a later
 * dinner needs), so they may have gone stale (#80). It's its own row: never
 * merged, moved as itself, ticked as at home in the inventory if what's at
 * home keeps, and bought again by Handla klart.
 */
export type ShoppingItem = ApiShoppingItem

/**
 * A shopping day's list. `stillShopping` is PROVISIONAL (#167, mock only):
 * the members still shopping the list: they've ticked something on it since it
 * was last finished and haven't pressed Handla klart. Missing means nobody.
 */
export type ShoppingList = Omit<ApiShoppingList, 'items'> & {
  items: ShoppingItem[]
  stillShopping?: Shopper[]
}

/** A household member shopping a list (#167, mock only). */
export type Shopper = {
  /** The member's user id, as Clerk has it. */
  memberId: string
  /** First name, for "Anna handlar fortfarande". */
  name: string
}

/** What a Handla klart did (#167, mock only). */
export type FinishResult = {
  /** True when the basket was bought and came off the list. */
  finished: boolean
  /** Who is still shopping, when it wasn't. */
  stillShopping: Shopper[]
  list: ShoppingList
}

/** A free-text item: added by hand, not from a recipe. */
export function isExtraItem(item: ShoppingItem): boolean {
  return item.ingredientId === null
}

/** A change to the lists, as the UI makes it and queues it offline. */
export type ShoppingOp =
  | {
      type: 'status'
      listId: string
      itemId: string
      status: ShoppingItemStatus
    }
  | {
      /** How much of the item is at home; null when none (or all of it). */
      type: 'atHome'
      listId: string
      itemId: string
      amount: number | null
    }
  | {
      /** Moves the item to another list, merged with the same ingredient. */
      type: 'move'
      listId: string
      itemId: string
      toListId: string
    }
  | {
      /**
       * On every list: removes the items marked as at home, and takes the
       * amounts found at home off the others.
       */
      type: 'confirmInventory'
    }
  | {
      /** Adds a free-text item to a list, to buy. */
      type: 'add'
      listId: string
      item: ExtraItemInput
    }
  | {
      /** Removes a free-text item from its list. */
      type: 'remove'
      listId: string
      itemId: string
    }
  | FinishOp

/**
 * Handla klart. The contract's `finishShoppingList` has no body: the ticks
 * sent before it decide what's in the basket, and the basket is bought. The
 * rest is PROVISIONAL (#167, mock only): `inBasket` and `forEveryone` go in a
 * body to the mock, which puts the basket in a shared basket and marks the
 * caller done. Without #167, `inBasket` only serves the optimistic view.
 */
export type FinishOp = {
  type: 'finish'
  listId: string
  /** The ids of everything in the caller's basket. */
  inBasket: string[]
  forEveryone: boolean
  /**
   * The caller's member id, to show the result before the server answers.
   * Not sent: the server knows who calls.
   */
  by?: string
}

/**
 * True while the shared basket (#167) is only the mock's. TODO(#167): remove
 * when the contract has it. Read when used, so a test can change it.
 */
export function sharedBasketIsMocked(): boolean {
  return import.meta.env.VITE_MOCK_API === 'true'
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

export async function listShoppingLists(): Promise<ShoppingList[]> {
  const { data } = await sdk.listShoppingLists({
    throwOnError: true
  })
  return data
}

/** What the server answered to one change, to patch the cache with. */
type Answer =
  | {
      kind: 'item'
      item: ShoppingItem
    }
  | {
      kind: 'list'
      list: ShoppingList
    }
  | {
      kind: 'lists'
      lists: ShoppingList[]
    }
  | undefined

/** Sends one change to the server. */
export async function sendShoppingOp(op: ShoppingOp): Promise<Answer> {
  switch (op.type) {
    case 'confirmInventory': {
      const { data } = await sdk.confirmShoppingInventory({
        throwOnError: true
      })
      return {
        kind: 'lists',
        lists: data
      }
    }
    case 'finish': {
      if (sharedBasketIsMocked()) {
        // TODO(#167): the basket body is only the mock's.
        const { data } = await client.post<
          {
            200: FinishResult
          },
          unknown,
          true
        >({
          security: bearer,
          url: '/api/v1/shopping-lists/{listId}/finish',
          path: {
            listId: op.listId
          },
          body: {
            inBasket: op.inBasket,
            forEveryone: op.forEveryone
          },
          headers: jsonHeaders,
          throwOnError: true
        })
        return {
          kind: 'list',
          list: data.list
        }
      }
      const { data } = await sdk.finishShoppingList({
        path: {
          listId: op.listId
        },
        throwOnError: true
      })
      return {
        kind: 'list',
        list: data
      }
    }
    case 'add': {
      // A replayed id answers 200 with the stored item: success like a 201.
      await sdk.addShoppingItem({
        path: {
          listId: op.listId
        },
        body: op.item,
        throwOnError: true
      })
      return undefined
    }
    case 'remove': {
      await sdk.removeShoppingItem({
        path: {
          listId: op.listId,
          itemId: op.itemId
        },
        throwOnError: true
      })
      return undefined
    }
    case 'move': {
      const { data } = await sdk.moveShoppingItem({
        path: {
          listId: op.listId,
          itemId: op.itemId
        },
        body: {
          toListId: op.toListId
        },
        throwOnError: true
      })
      return {
        kind: 'list',
        list: data
      }
    }
    case 'status': {
      const { data } = await sdk.setShoppingItemStatus({
        path: {
          listId: op.listId,
          itemId: op.itemId
        },
        body: {
          status: op.status
        },
        throwOnError: true
      })
      return {
        kind: 'item',
        item: data
      }
    }
    case 'atHome': {
      const { data } = await sdk.setShoppingItemAtHome({
        path: {
          listId: op.listId,
          itemId: op.itemId
        },
        body: {
          amount: op.amount
        },
        throwOnError: true
      })
      return {
        kind: 'item',
        item: data
      }
    }
  }
}

/** How often an open list asks for the others' changes. */
export const LIVE_REFRESH_MS = 10_000

/** How long the lists are kept on the phone for offline use: a week. */
export const OFFLINE_MAX_AGE_MS = 7 * 24 * 60 * 60 * 1000

export const shoppingListsQueryOptions = () =>
  queryOptions({
    queryKey: [
      'shopping-lists'
    ],
    queryFn: listShoppingLists,
    // The backend answers ETag and 304 while nothing changed. This is the
    // fallback while there is no push connection; the page turns it off
    // while a frame arrived in the last 60 s (useLiveShopping, #238).
    refetchInterval: LIVE_REFRESH_MS,
    // Kept on the phone for the offline cache.
    gcTime: OFFLINE_MAX_AGE_MS
  })

export const SHOPPING_OP_KEY = [
  'shopping-lists',
  'change'
] as const

/**
 * The queue shopping changes are sent in, one at a time. Edits of the plan
 * join it too (#81 review): the server works out what was bought, and what a
 * plan edit leaves unused, from the changes it has, so an edit mustn't
 * overtake ticks or a Handla klart still waiting to be sent.
 */
export const SHOPPING_QUEUE = {
  id: 'shopping'
} as const

/** Puts what the server answered in the cached lists, without a re-read. */
function patchLists(
  queryClient: QueryClient,
  op: ShoppingOp,
  answer: Answer
): void {
  if (!answer) return
  queryClient.setQueryData<ShoppingList[]>(
    shoppingListsQueryOptions().queryKey,
    (lists) => {
      if (!lists) return lists
      switch (answer.kind) {
        case 'lists':
          return answer.lists
        case 'item':
          return lists.map((list) =>
            'listId' in op && list.id === op.listId
              ? {
                  ...list,
                  items: list.items.map((item) =>
                    item.id === answer.item.id
                      ? {
                          ...item,
                          ...answer.item
                        }
                      : item
                  )
                }
              : list
          )
        case 'list': {
          // A move answers the list it went to; the row leaves the other.
          const moved = op.type === 'move' ? applyOp(lists, op) : lists
          return moved.map((list) =>
            list.id === answer.list.id ? answer.list : list
          )
        }
      }
    }
  )
}

/**
 * The changes in the queue that haven't settled yet: those waiting and the one
 * being settled, which is still pending while its callbacks run.
 */
export function queueLength(queryClient: QueryClient): number {
  return queryClient.getMutationCache().findAll({
    predicate: (mutation) =>
      mutation.options.scope?.id === SHOPPING_QUEUE.id &&
      mutation.state.status === 'pending'
  }).length
}

/**
 * The server turned a change down (a list or item that is gone, an amount that
 * is too large): it is dropped and the user is told (#286). Count of changes
 * dropped since the notice was last dismissed.
 */
let dropped = 0
// True when one of the dropped changes was a Handla klart (#288).
let finishDropped = false
const droppedListeners = new Set<() => void>()

export function droppedChangesCount(): number {
  return dropped
}

export function subscribeDroppedChanges(listener: () => void): () => void {
  droppedListeners.add(listener)
  return () => droppedListeners.delete(listener)
}

/** True when a Handla klart was among the dropped changes (#288). */
export function finishWasDropped(): boolean {
  return finishDropped
}

export function dismissDroppedChanges(): void {
  dropped = 0
  finishDropped = false
  for (const listener of droppedListeners) listener()
}

function noteDropped(op: ShoppingOp): void {
  dropped += 1
  if (op.type === 'finish') finishDropped = true
  for (const listener of droppedListeners) listener()
}

/**
 * The change mutation's defaults, registered on the query client so a
 * change saved on the phone while offline can still be sent after a reload,
 * when the component that made it is gone.
 */
export function registerShoppingMutations(queryClient: QueryClient) {
  queryClient.setMutationDefaults(SHOPPING_OP_KEY, {
    mutationFn: sendShoppingOp,
    // One at a time, in the order they were made.
    scope: SHOPPING_QUEUE,
    // A dropped signal in the store shouldn't lose a change. While the phone
    // is offline the mutation is paused rather than failed, and continues
    // when the signal returns. Errors from the server (a 404 for an item
    // that's gone) aren't retried; the lists are read again instead.
    retry: (failureCount, error) => failureCount < 5 && !hasStatus(error),
    // The answer is put in the cache, so a drained queue of 20 ticks is not
    // 20 reads of every list.
    onSuccess: (answer, op) => patchLists(queryClient, op, answer),
    onError: (error, op) => {
      // A 4xx says the change no longer fits the lists: tell the user.
      if (rejectedByServer(error)) noteDropped(op)
    },
    onSettled: async (answer, error, op) => {
      // Read the lists once the queue is empty, or at once after an error.
      // A change with no answer to patch with (add, remove) reads them too.
      if (error || !answer || queueLength(queryClient) <= 1) {
        await queryClient.invalidateQueries({
          queryKey: shoppingListsQueryOptions().queryKey
        })
      }
      if (error && op.type === 'finish' && rejectedByServer(error)) {
        returnBasketToBuy(queryClient, op)
      }
    }
  } satisfies MutationOptions<Answer, Error, ShoppingOp>)
}

/**
 * A Handla klart the server turned down leaves the ticks it was sent after
 * (#288): the items that are still in the basket on the freshly read list are
 * put back to buy, so they aren't left in a basket that was never bought.
 */
function returnBasketToBuy(queryClient: QueryClient, op: FinishOp): void {
  const list = queryClient
    .getQueryData<ShoppingList[]>(shoppingListsQueryOptions().queryKey)
    ?.find((candidate) => candidate.id === op.listId)
  if (!list) return
  for (const item of list.items) {
    if (item.status !== 'inBasket' || !op.inBasket.includes(item.id)) continue
    new MutationObserver<Answer, Error, ShoppingOp>(queryClient, {
      mutationKey: SHOPPING_OP_KEY
    })
      .mutate({
        type: 'status',
        listId: op.listId,
        itemId: item.id,
        status: 'toBuy'
      } satisfies ShoppingOp)
      .catch(() => undefined)
  }
}

function hasStatus(error: unknown): boolean {
  return typeof error === 'object' && error !== null && 'status' in error
}

function rejectedByServer(error: unknown): boolean {
  if (typeof error !== 'object' || error === null || !('status' in error)) {
    return false
  }
  const status = (
    error as {
      status: unknown
    }
  ).status
  return typeof status === 'number' && status >= 400 && status < 500
}

/** Changes a list. Works offline: see above. */
export function useShoppingOp() {
  return useMutation<Answer, Error, ShoppingOp>({
    mutationKey: SHOPPING_OP_KEY
  })
}

/**
 * Handla klart. Without the shared basket (#167) in the contract, the ticks
 * still waiting to be sent are kept: `finishShoppingList` has no body, so
 * dropping them would lose them. Against the mock (#167) the basket goes in
 * one request, so the unsent ticks into the basket for that list are dropped:
 * the request covers them. Other waiting changes, such as unticks, moves and
 * amounts at home, are still sent, before it.
 */
export function useFinishShop() {
  const queryClient = useQueryClient()
  const change = useShoppingOp()
  return (op: FinishOp) => {
    // TODO(#167): drop this with the mock.
    if (sharedBasketIsMocked()) dropQueuedTicks(queryClient, op.listId)
    change.mutate(op)
  }
}

/** Drops the unsent ticks into the basket for a list. */
export function dropQueuedTicks(queryClient: QueryClient, listId: string) {
  const cache = queryClient.getMutationCache()
  for (const mutation of cache.findAll({
    mutationKey: SHOPPING_OP_KEY,
    status: 'pending'
  })) {
    const op = mutation.state.variables as ShoppingOp | undefined
    // One being sent right now can't be stopped; it's harmless.
    if (
      mutation.state.isPaused &&
      op?.type === 'status' &&
      op.listId === listId &&
      op.status === 'inBasket'
    ) {
      cache.remove(mutation)
    }
  }
}

/**
 * Changes not yet confirmed by the server, oldest first: still sending, or
 * waiting for the signal. They're shown on top of the server's lists.
 */
export function usePendingOps(): ShoppingOp[] {
  return useMutationState({
    filters: {
      mutationKey: SHOPPING_OP_KEY,
      status: 'pending'
    },
    select: (mutation) => mutation.state.variables as ShoppingOp
  })
}

/** The lists with the changes not yet confirmed applied. */
export function withPendingOps(
  lists: ShoppingList[],
  pending: ShoppingOp[]
): ShoppingList[] {
  return applyOps(lists, pending)
}

/** Re-reads the lists, e.g. after confirming a plan. */
export function useRefreshShoppingLists() {
  const queryClient = useQueryClient()
  return () =>
    queryClient.invalidateQueries({
      queryKey: shoppingListsQueryOptions().queryKey
    })
}
