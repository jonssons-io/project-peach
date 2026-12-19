// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import {
  act,
  cleanup,
  render,
  renderHook,
  screen,
  waitFor
} from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { registerChangeQueues } from '@/api/change-queue'
import { DroppedChangesNotice } from '@/api/DroppedChangesNotice'
import { client } from '@/api/generated/client.gen'
import type { StoreCategory } from '@/features/ingredients/api'
import { storeCategoriesQueryOptions } from '@/features/ingredients/api'
import { createMockHandler, seedData } from '@/features/ingredients/mock-api'
import { tk } from '@/test/tk'
import {
  applyStoreOrder,
  moveCategory,
  storeOrderChanges,
  useStoreOrder
} from './store-order'

afterEach(() => {
  cleanup()
})

const cat = (id: string): StoreCategory => ({
  id,
  name: id.toUpperCase()
})
const ids = (categories: StoreCategory[]) => categories.map((c) => c.id)

describe('applyStoreOrder', () => {
  it('sorts by the order and puts categories not in it last', () => {
    const categories = [
      cat('a'),
      cat('b'),
      cat('new'),
      cat('c')
    ]
    expect(
      ids(
        applyStoreOrder(categories, [
          'c',
          'a',
          'b'
        ])
      )
    ).toEqual([
      'c',
      'a',
      'b',
      'new'
    ])
  })
})

describe('moveCategory', () => {
  const categories = [
    cat('a'),
    cat('hidden'),
    cat('b'),
    cat('c')
  ]

  it('puts a category moved down after the target', () => {
    expect(moveCategory(categories, 'a', 'b')).toEqual([
      'hidden',
      'b',
      'a',
      'c'
    ])
  })

  it('puts a category moved up before the target', () => {
    expect(moveCategory(categories, 'c', 'hidden')).toEqual([
      'a',
      'c',
      'hidden',
      'b'
    ])
  })
})

function setup(answer: (ids: string[]) => Response) {
  const sent: string[][] = []
  client.setConfig({
    baseUrl: 'https://api.test',
    fetch: vi.fn<typeof fetch>(async (input) => {
      const request = input as Request
      const body = (await request.json()) as {
        ids: string[]
      }
      expect(request.method).toBe('PUT')
      expect(new URL(request.url).pathname).toBe(
        '/api/v1/store-categories/order'
      )
      sent.push(body.ids)
      return answer(body.ids)
    })
  })
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
        staleTime: Number.POSITIVE_INFINITY,
        queryFn: () => new Promise(() => {})
      }
    }
  })
  registerChangeQueues(queryClient, [
    storeOrderChanges
  ])
  const categories = [
    cat('a'),
    cat('b'),
    cat('c')
  ]
  queryClient.setQueryData(storeCategoriesQueryOptions().queryKey, categories)
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
  const hook = renderHook(
    () =>
      useStoreOrder(
        queryClient.getQueryData(storeCategoriesQueryOptions().queryKey) ?? []
      ),
    {
      wrapper
    }
  )
  return {
    sent,
    hook,
    queryClient,
    wrapper
  }
}

describe('useStoreOrder', () => {
  it('shows the new order at once and saves it', async () => {
    let release = () => {}
    const { sent, hook } = setup((order) => {
      // Held until released, to see the order before the answer.
      return new Promise<Response>((resolve) => {
        release = () => resolve(Response.json(order.map(cat)))
      }) as unknown as Response
    })

    act(() => hook.result.current.move('c', 'a'))

    await waitFor(() =>
      expect(ids(hook.result.current.categories)).toEqual([
        'c',
        'a',
        'b'
      ])
    )
    expect(sent).toEqual([
      [
        'c',
        'a',
        'b'
      ]
    ])
    act(() => release())
    await waitFor(() =>
      expect(ids(hook.result.current.categories)).toEqual([
        'c',
        'a',
        'b'
      ])
    )
  })

  it('brings the old order back, and says so, when saving fails', async () => {
    const { hook, wrapper } = setup(() =>
      Response.json(
        {
          status: 422,
          title: 'Unprocessable Entity'
        },
        {
          status: 422
        }
      )
    )

    render(<DroppedChangesNotice />, {
      wrapper
    })

    act(() => hook.result.current.move('a', 'c'))

    expect((await screen.findByRole('status')).textContent).toBe(
      `${tk('shopping.page.orderFailed')}${tk('common.close')}`
    )
    expect(ids(hook.result.current.categories)).toEqual([
      'a',
      'b',
      'c'
    ])
  })
})

describe('the mock order endpoint', () => {
  const put = (body: unknown) =>
    new Request('https://api.test/api/v1/store-categories/order', {
      method: 'PUT',
      body: JSON.stringify(body)
    })

  it('saves an order that lists every category once', async () => {
    const data = seedData()
    const handle = createMockHandler(data)
    const order = ids(data.storeCategories).reverse()

    const response = await handle(
      put({
        ids: order
      })
    )

    expect(response?.status).toBe(200)
    expect(ids((await response?.json()) as StoreCategory[])).toEqual(order)
    const list = await handle(
      new Request('https://api.test/api/v1/store-categories')
    )
    expect(ids((await list?.json()) as StoreCategory[])).toEqual(order)
  })

  it('answers 422 for a missing or unknown id', async () => {
    const data = seedData()
    const handle = createMockHandler(data)
    const [first, ...rest] = ids(data.storeCategories)

    expect(
      (
        await handle(
          put({
            ids: rest
          })
        )
      )?.status
    ).toBe(422)
    expect(
      (
        await handle(
          put({
            ids: [
              ...rest,
              'unknown'
            ]
          })
        )
      )?.status
    ).toBe(422)
    expect(
      (
        await handle(
          put({
            ids: [
              first,
              ...rest
            ]
          })
        )
      )?.status
    ).toBe(200)
  })
})
