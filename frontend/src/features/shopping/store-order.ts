// The household's store order (#166), on the contract from #169:
//   GET /api/v1/store-categories -> the categories in store order. The ones
//       a household had before store orders existed start A–Ö; every
//       category added since goes last.
//   PUT /api/v1/store-categories/order { ids } -> the categories in the new
//       order. Every category of the household, once each; a missing,
//       unknown or repeated id is 422.
import { defineChangeQueue, useAddChange, useShown } from '@/api/change-queue'
import { updateStoreCategoryOrder } from '@/api/generated/sdk.gen'
import {
  type StoreCategory,
  storeCategoriesQueryOptions
} from '@/features/ingredients/api'

export async function sendStoreOrder(ids: string[]): Promise<StoreCategory[]> {
  const { data } = await updateStoreCategoryOrder({
    body: {
      ids
    },
    throwOnError: true
  })
  return data
}

/**
 * New orders. They work offline like the shopping changes: kept on the
 * phone, sent one at a time when there is a signal, and shown at once
 * (src/api/change-queue.ts). An order the server turns down (a 422 when
 * another member added a category meanwhile) is dropped, so the order the
 * server has comes back, and the user is told.
 */
export const storeOrderChanges = defineChangeQueue<
  string[],
  StoreCategory[],
  StoreCategory[]
>({
  key: [
    'store-categories',
    'order'
  ],
  lane: 'store-order',
  send: sendStoreOrder,
  apply: applyStoreOrder,
  data: storeCategoriesQueryOptions().queryKey,
  patch: (_categories, _ids, answer) => answer,
  rejected: () => 'shopping.page.orderFailed'
})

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
 * any order not yet confirmed by the server on top, and a way to save a new
 * one.
 */
export function useStoreOrder(categories: StoreCategory[]) {
  const save = useAddChange(storeOrderChanges)
  const ordered = useShown(storeOrderChanges, categories)
  return {
    categories: ordered,
    move: (id: string, targetId: string) =>
      save(moveCategory(ordered, id, targetId))
  }
}
