// PROVISIONAL (#77): the shopping list endpoints aren't in
// backend/openapi/peach.yaml yet (#76 publishes them). These hand-written
// types and calls follow the contract's conventions from #90 (kebab-case
// plural paths under /api/v1, camelCase JSON, bearer auth, ProblemDetails
// errors). TODO(#76): once the contract is merged, regenerate the client and
// replace this file's types and request functions with the generated ones;
// the query options and hooks below are the only thing the UI imports.
//
// The shape assumed here:
//   GET  /api/v1/shopping-lists
//        -> ShoppingList[]  (every shopping day of the active plan, by day,
//           empty ones included)
//   PUT  /api/v1/shopping-lists/{listId}/items/{itemId}/status
//        { status } -> ShoppingItem
//   PUT  /api/v1/shopping-lists/{listId}/items/{itemId}/at-home
//        { amount: number | null } -> ShoppingItem
//   POST /api/v1/shopping-lists/{listId}/items/{itemId}/move
//        { toListId } -> ShoppingList (the list it went to)
//   POST /api/v1/shopping-lists/{listId}/finish
//        { inBasket: [itemId…], forEveryone: boolean } -> FinishResult
//        PROVISIONAL (#168, until #167 publishes it): the caller's basket in
//        one request. The listed items go in the shared basket and the
//        caller is done shopping. The basket is bought, and comes off the
//        list, only once nobody is still shopping, or with `forEveryone`.
//   POST /api/v1/shopping-lists/confirm-inventory
//        -> ShoppingList[] (the inventory, for every list at once)
//   POST /api/v1/shopping-lists/{listId}/items          (#79, extra items)
//        { id, name, amount, unit, storeCategoryId } -> 201 ShoppingItem
//        The id is made on the phone, so an item added offline can be
//        checked off or removed before it's sent. Sending the same id again
//        changes nothing and answers 200 with the item.
//   DELETE /api/v1/shopping-lists/{listId}/items/{itemId}  (#79)
//        -> 204. Only free-text items can be removed (409 for others). An
//        item already gone is 404.
// What each one does is in ops.ts. Setting a status or an amount sets it
// rather than toggling, so a change made offline can be sent again later
// without undoing itself. The last write wins. An unknown list or item is
// 404.
import {
  type MutationOptions,
  type QueryClient,
  queryOptions,
  useMutation,
  useMutationState,
  useQueryClient
} from '@tanstack/react-query'
import { client } from '@/api/generated/client.gen'
import type { BaseUnit } from '@/features/ingredients/api'
import { applyOps } from './ops'

/**
 * `big`: the big shop before the plan starts, with everything for the first
 * week plus all dry and frozen goods for the whole plan. `perishables`: the
 * fresh goods for one later week of the plan.
 */
export type ShoppingListKind = 'big' | 'perishables'

/**
 * - `toBuy`: still on the list.
 * - `inBasket`: picked up in the store; gone for good when the shop is
 *   finished.
 * - `haveAtHome`: all of it found at home before going; gone for good when
 *   the inventory is confirmed.
 * - `nextTime`: not bought this time; back on the list, to buy, when the
 *   shop is finished.
 */
export type ItemStatus = 'toBuy' | 'inBasket' | 'haveAtHome' | 'nextTime'

export type ShoppingItem = {
  id: string
  /**
   * The ingredient the item is for, with the amounts from every recipe in
   * the list's dinners added up. Null for a free-text item (#79).
   */
  ingredientId: string | null
  /** The ingredient's name when the list was made, or the free text. */
  name: string
  /** What to buy, in `unit`; null when a free-text item has no amount. */
  amount: number | null
  unit: BaseUnit | null
  /** Where in the store; null when it has none. */
  storeCategoryId: string | null
  status: ItemStatus
  /**
   * Part of `amount` found at home in the inventory, e.g. 800 g of 1 kg
   * pasta, or null. Confirming the inventory takes it off `amount` for good.
   */
  atHomeAmount: number | null
  /**
   * PROVISIONAL (#81): bought before for a dinner that has since moved to a
   * later week, so it may have gone stale. It's its own row, which the
   * inventory ticks as at home if what's at home keeps. Missing means false.
   */
  previouslyBought?: boolean
}

export type ShoppingList = {
  id: string
  planId: string
  kind: ShoppingListKind
  /** The day to shop, YYYY-MM-DD. */
  shoppingDay: string
  /** The first and last dinner day the list buys for, YYYY-MM-DD. */
  firstDay: string
  lastDay: string
  /** Empty when there's nothing (left) to buy that day. */
  items: ShoppingItem[]
  /**
   * True once everything on it was bought or at home. An empty list that
   * isn't finished never had anything to buy.
   */
  finished: boolean
  /**
   * PROVISIONAL (#168): the members still shopping the list: they've ticked
   * something on it since it was last finished and haven't pressed Handla
   * klart. Missing means nobody.
   */
  stillShopping?: Shopper[]
}

/** A household member shopping a list (#168). */
export type Shopper = {
  /** The member's user id, as Clerk has it. */
  memberId: string
  /** First name, for "Anna handlar fortfarande". */
  name: string
}

/** What a Handla klart did (#168). */
export type FinishResult = {
  /** True when the basket was bought and came off the list. */
  finished: boolean
  /** Who is still shopping, when it wasn't. */
  stillShopping: Shopper[]
  list: ShoppingList
}

/**
 * A free-text item to add, "Tandkräm" or "Kaffe 2 paket". The id is made on
 * the phone (a UUID), so the item can be changed before it's been sent.
 */
export type ExtraItemInput = {
  id: string
  name: string
  amount: number | null
  unit: BaseUnit | null
  storeCategoryId: string | null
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
      status: ItemStatus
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
      /** Adds a free-text item to a list, to buy (#79). */
      type: 'add'
      listId: string
      item: ExtraItemInput
    }
  | {
      /** Removes a free-text item from its list (#79). */
      type: 'remove'
      listId: string
      itemId: string
    }
  | FinishOp

/**
 * Handla klart (#168): puts `inBasket` in the shared basket and marks the
 * caller done. When nobody else is still shopping, or `forEveryone`, the
 * basket is bought: it comes off the list and the items for next time go
 * back on it. Items marked as at home wait for the inventory.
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
  const { data } = await client.get<
    {
      200: ShoppingList[]
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/shopping-lists',
    throwOnError: true
  })
  return data
}

/** Sends one change to the server. */
export async function sendShoppingOp(op: ShoppingOp): Promise<void> {
  if (op.type === 'confirmInventory') {
    await client.post<
      {
        200: ShoppingList[]
      },
      unknown,
      true
    >({
      security: bearer,
      url: '/api/v1/shopping-lists/confirm-inventory',
      throwOnError: true
    })
    return
  }
  if (op.type === 'finish') {
    await client.post<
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
    return
  }
  if (op.type === 'add') {
    await client.post<
      {
        200: ShoppingItem
        201: ShoppingItem
      },
      unknown,
      true
    >({
      security: bearer,
      url: '/api/v1/shopping-lists/{listId}/items',
      path: {
        listId: op.listId
      },
      body: op.item,
      headers: jsonHeaders,
      throwOnError: true
    })
    return
  }
  const path = {
    listId: op.listId,
    itemId: op.itemId
  }
  if (op.type === 'remove') {
    await client.delete<
      {
        204: undefined
      },
      unknown,
      true
    >({
      security: bearer,
      url: '/api/v1/shopping-lists/{listId}/items/{itemId}',
      path,
      throwOnError: true
    })
    return
  }
  if (op.type === 'move') {
    await client.post<
      {
        200: ShoppingList
      },
      unknown,
      true
    >({
      security: bearer,
      url: '/api/v1/shopping-lists/{listId}/items/{itemId}/move',
      path,
      body: {
        toListId: op.toListId
      },
      headers: jsonHeaders,
      throwOnError: true
    })
    return
  }
  await client.put<
    {
      200: ShoppingItem
    },
    unknown,
    true
  >({
    security: bearer,
    url:
      op.type === 'status'
        ? '/api/v1/shopping-lists/{listId}/items/{itemId}/status'
        : '/api/v1/shopping-lists/{listId}/items/{itemId}/at-home',
    path,
    body:
      op.type === 'status'
        ? {
            status: op.status
          }
        : {
            amount: op.amount
          },
    headers: jsonHeaders,
    throwOnError: true
  })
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
    // TODO(#76): replace polling with the backend's live updates once the
    // contract says how they're pushed. Until then an open list (in a
    // visible tab) refreshes itself, and again when the signal returns.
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
    onSettled: () =>
      queryClient.invalidateQueries({
        queryKey: shoppingListsQueryOptions().queryKey
      })
  } satisfies MutationOptions<void, Error, ShoppingOp>)
}

function hasStatus(error: unknown): boolean {
  return typeof error === 'object' && error !== null && 'status' in error
}

/** Changes a list. Works offline: see above. */
export function useShoppingOp() {
  return useMutation<void, Error, ShoppingOp>({
    mutationKey: SHOPPING_OP_KEY
  })
}

/**
 * Handla klart (#168). The basket goes in one request, so the ticks into
 * the basket for that list that are still waiting to be sent are dropped:
 * the request covers them. Other waiting changes, such as unticks, moves and
 * amounts at home, are still sent, before it.
 */
export function useFinishShop() {
  const queryClient = useQueryClient()
  const change = useShoppingOp()
  return (op: FinishOp) => {
    dropQueuedTicks(queryClient, op.listId)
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
