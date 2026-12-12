// PROVISIONAL (#170): the household's store order isn't in
// backend/openapi/peach.yaml yet (#169 publishes it). The shape assumed
// here, posted on #169:
//   GET /api/v1/store-categories
//       -> StoreCategory[] in the household's store order (A–Ö until someone
//          changes it; a category added later goes last)
//   PUT /api/v1/store-categories/order
//       { ids: [storeCategoryId…] } -> StoreCategory[] in the new order.
//       Every category of the household, once each; missing or unknown
//       ids are 422.
// TODO(#169): once the contract is merged, regenerate the client and use the
// generated call in sendStoreOrder.
import {
  type MutationOptions,
  type QueryClient,
  useMutation,
  useMutationState,
  useQueryClient
} from '@tanstack/react-query'
import { client } from '@/api/generated/client.gen'
import {
  type StoreCategory,
  storeCategoriesQueryOptions
} from '@/features/ingredients/api'

export const STORE_ORDER_KEY = [
  'store-categories',
  'order'
] as const

/** New orders are sent one at a time, in the order they were made. */
const STORE_ORDER_QUEUE = {
  id: 'store-order'
} as const

export async function sendStoreOrder(ids: string[]): Promise<StoreCategory[]> {
  const { data } = await client.put<
    {
      200: StoreCategory[]
    },
    unknown,
    true
  >({
    security: [
      {
        scheme: 'bearer',
        type: 'http'
      }
    ],
    url: '/api/v1/store-categories/order',
    body: {
      ids
    },
    headers: {
      'Content-Type': 'application/json'
    },
    throwOnError: true
  })
  return data
}

function hasStatus(error: unknown): boolean {
  return typeof error === 'object' && error !== null && 'status' in error
}

/**
 * The order mutation's defaults, registered on the query client like the
 * shopping changes: an order made offline is kept on the phone and sent
 * when the signal returns, also after a reload.
 */
export function registerStoreOrderMutations(queryClient: QueryClient) {
  const { queryKey } = storeCategoriesQueryOptions()
  queryClient.setMutationDefaults(STORE_ORDER_KEY, {
    mutationFn: sendStoreOrder,
    scope: STORE_ORDER_QUEUE,
    // A dropped signal is retried; an answer from the server (a 422 when
    // another member added a category meanwhile) isn't.
    retry: (failureCount, error) => failureCount < 5 && !hasStatus(error),
    onSuccess: (categories) => queryClient.setQueryData(queryKey, categories),
    onSettled: () =>
      queryClient.invalidateQueries({
        queryKey
      })
  } satisfies MutationOptions<StoreCategory[], Error, string[]>)
}

/**
 * The categories in `ids`' order. Any not in it (added since) go last, in
 * the order they came.
 */
export function applyStoreOrder(
  categories: StoreCategory[],
  ids: string[]
): StoreCategory[] {
  const position = new Map(
    ids.map((id, index) => [
      id,
      index
    ])
  )
  const rank = (category: StoreCategory) =>
    position.get(category.id) ?? Number.POSITIVE_INFINITY
  return categories
    .map((category, index) => ({
      category,
      index
    }))
    .sort((a, b) => rank(a.category) - rank(b.category) || a.index - b.index)
    .map(({ category }) => category)
}

/**
 * Moves the category `id` to where `targetId` is, the way a drag does:
 * moving down puts it after the target, moving up before it.
 */
export function moveCategory(
  categories: StoreCategory[],
  id: string,
  targetId: string
): string[] {
  const ids = categories.map((category) => category.id)
  const from = ids.indexOf(id)
  const to = ids.indexOf(targetId)
  if (from === -1 || to === -1 || from === to) return ids
  ids.splice(from, 1)
  ids.splice(to, 0, id)
  return ids
}

/**
 * The household's store order for the shopping page: the categories with
 * any order not yet confirmed by the server on top, a way to save a new
 * one, and whether the last save failed. A failed save drops out of the
 * pending orders, so the order the server has comes back by itself.
 */
export function useStoreOrder(categories: StoreCategory[]) {
  const queryClient = useQueryClient()
  const save = useMutation<StoreCategory[], Error, string[]>({
    mutationKey: STORE_ORDER_KEY
  })
  const pending = useMutationState({
    filters: {
      mutationKey: STORE_ORDER_KEY,
      status: 'pending'
    },
    select: (mutation) => mutation.state.variables as string[]
  })
  const failed = useMutationState({
    filters: {
      mutationKey: STORE_ORDER_KEY,
      status: 'error'
    },
    select: (mutation) => mutation.state.submittedAt
  })
  const latest = pending.at(-1)
  const ordered = latest ? applyStoreOrder(categories, latest) : categories

  const dismissError = () => {
    const cache = queryClient.getMutationCache()
    for (const mutation of cache.findAll({
      mutationKey: STORE_ORDER_KEY,
      status: 'error'
    })) {
      cache.remove(mutation)
    }
  }

  return {
    categories: ordered,
    move: (id: string, targetId: string) => {
      dismissError()
      save.mutate(moveCategory(ordered, id, targetId))
    },
    failed: failed.length > 0 && pending.length === 0,
    dismissError
  }
}
