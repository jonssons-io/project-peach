// @vitest-environment jsdom
import {
  onlineManager,
  QueryClient,
  QueryClientProvider,
  QueryObserver
} from '@tanstack/react-query'
import { renderHook } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { client } from '@/api/generated/client.gen'
import {
  dismissDroppedChanges,
  droppedChangesCount,
  finishWasDropped,
  registerShoppingMutations,
  SHOPPING_OP_KEY,
  type ShoppingList,
  type ShoppingOp,
  shoppingListsQueryOptions,
  useFinishShop,
  withPendingOps
} from './api'

describe('changes made offline', () => {
  afterEach(() => {
    onlineManager.setOnline(true)
  })

  it('wait while offline and are sent in order when back online', async () => {
    const sent: string[] = []
    client.setConfig({
      baseUrl: 'https://api.test',
      fetch: vi.fn<typeof fetch>(async (input) => {
        const request = input as Request
        const body = request.body ? await request.json() : {}
        sent.push(
          `${request.method} ${new URL(request.url).pathname} ${body.status ?? ''}`.trim()
        )
        return Response.json({})
      })
    })
    const queryClient = new QueryClient()
    // As the provider does: resumes paused mutations when back online.
    queryClient.mount()
    registerShoppingMutations(queryClient)
    onlineManager.setOnline(false)

    const send = (op: ShoppingOp) =>
      queryClient
        .getMutationCache()
        .build(queryClient, {
          mutationKey: SHOPPING_OP_KEY
        })
        .execute(op)

    const done = [
      send({
        type: 'status',
        listId: 'l1',
        itemId: 'i1',
        status: 'inBasket'
      }),
      send({
        type: 'move',
        listId: 'l1',
        itemId: 'i2',
        toListId: 'l2'
      }),
      send({
        type: 'finish',
        listId: 'l1',
        inBasket: [],
        forEveryone: false
      })
    ]
    await vi.waitFor(() =>
      expect(
        queryClient
          .getMutationCache()
          .getAll()
          .filter((mutation) => mutation.state.isPaused)
      ).toHaveLength(3)
    )
    expect(sent).toEqual([])

    onlineManager.setOnline(true)
    await Promise.all(done)
    expect(sent).toEqual([
      'PUT /api/v1/shopping-lists/l1/items/i1/status inBasket',
      'POST /api/v1/shopping-lists/l1/items/i2/move',
      'POST /api/v1/shopping-lists/l1/finish'
    ])
    queryClient.unmount()
  })
})

function setup(answer: (request: Request) => Response | Promise<Response>) {
  const sent: string[] = []
  client.setConfig({
    baseUrl: 'https://api.test',
    fetch: vi.fn<typeof fetch>(async (input) => {
      const request = input as Request
      const body = request.body ? await request.json() : {}
      sent.push(
        `${request.method} ${new URL(request.url).pathname} ${JSON.stringify(body)}`
      )
      return answer(request)
    })
  })
  const queryClient = new QueryClient()
  queryClient.mount()
  registerShoppingMutations(queryClient)
  const send = (op: ShoppingOp) =>
    queryClient
      .getMutationCache()
      .build(queryClient, {
        mutationKey: SHOPPING_OP_KEY
      })
      .execute(op)
  return {
    sent,
    queryClient,
    send
  }
}

/** Ticks and a Handla klart made offline, then sent through `useFinishShop`. */
async function finishOffline() {
  const { sent, queryClient, send } = setup(() => Response.json({}))
  onlineManager.setOnline(false)
  const queue = (op: ShoppingOp) => {
    void send(op).catch(() => undefined)
  }
  queue({
    type: 'status',
    listId: 'l1',
    itemId: 'i1',
    status: 'inBasket'
  })
  queue({
    type: 'status',
    listId: 'l1',
    itemId: 'i2',
    status: 'toBuy'
  })
  await vi.waitFor(() =>
    expect(
      queryClient
        .getMutationCache()
        .getAll()
        .filter((mutation) => mutation.state.isPaused)
    ).toHaveLength(2)
  )
  const { result } = renderHook(() => useFinishShop(), {
    wrapper: ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    )
  })
  result.current({
    type: 'finish',
    listId: 'l1',
    inBasket: [
      'i1'
    ],
    forEveryone: false,
    by: 'me'
  })
  onlineManager.setOnline(true)
  return {
    sent,
    queryClient
  }
}

describe('Handla klart', () => {
  afterEach(() => {
    onlineManager.setOnline(true)
    vi.unstubAllEnvs()
  })

  it('keeps the queued ticks and sends no body while the contract has no basket (#286)', async () => {
    const { sent, queryClient } = await finishOffline()
    await vi.waitFor(() => expect(sent).toHaveLength(3))
    expect(sent).toEqual([
      'PUT /api/v1/shopping-lists/l1/items/i1/status {"status":"inBasket"}',
      'PUT /api/v1/shopping-lists/l1/items/i2/status {"status":"toBuy"}',
      'POST /api/v1/shopping-lists/l1/finish {}'
    ])
    queryClient.unmount()
  })

  it('against the mock (#167) drops the unsent ticks into the basket and sends the basket', async () => {
    vi.stubEnv('VITE_MOCK_API', 'true')
    const { sent, queryClient } = await finishOffline()
    await vi.waitFor(() => expect(sent).toHaveLength(2))
    expect(sent).toEqual([
      'PUT /api/v1/shopping-lists/l1/items/i2/status {"status":"toBuy"}',
      'POST /api/v1/shopping-lists/l1/finish {"inBasket":["i1"],"forEveryone":false}'
    ])
    queryClient.unmount()
  })
})

const item = (id: string, status: 'toBuy' | 'inBasket') => ({
  id,
  ingredientId: `ing-${id}`,
  name: id,
  amount: 1,
  unit: null,
  storeCategoryId: null,
  status,
  atHomeAmount: null,
  previouslyBought: false
})

const list = (id: string): ShoppingList => ({
  id,
  planId: 'p1',
  kind: 'big',
  shoppingDay: '2026-12-21',
  firstDay: '2026-12-21',
  lastDay: '2026-12-27',
  items: [
    item('a', 'toBuy'),
    item('b', 'toBuy')
  ],
  finished: false
})

describe('reading the lists again (#286)', () => {
  it('patches the lists from each answer and reads them once when the queue is empty', async () => {
    let reads = 0
    const { queryClient, send } = setup((request) => {
      if (request.method === 'GET') {
        reads += 1
        return Response.json([
          list('l1')
        ])
      }
      const id = new URL(request.url).pathname.split('/')[6]
      return Response.json(item(id, 'inBasket'))
    })
    queryClient.setQueryData(shoppingListsQueryOptions().queryKey, [
      list('l1')
    ])
    new QueryObserver(queryClient, {
      ...shoppingListsQueryOptions(),
      staleTime: Number.POSITIVE_INFINITY
    }).subscribe(() => undefined)
    // Two changes in the queue at once: one read, after the last.
    await Promise.all([
      send({
        type: 'status',
        listId: 'l1',
        itemId: 'a',
        status: 'inBasket'
      }),
      send({
        type: 'status',
        listId: 'l1',
        itemId: 'b',
        status: 'inBasket'
      })
    ])
    await vi.waitFor(() => expect(reads).toBe(1))
    queryClient.unmount()
  })

  it('reads the lists at once after an error, and says the change was dropped', async () => {
    let reads = 0
    const { queryClient, send } = setup((request) => {
      if (request.method === 'GET') {
        reads += 1
        return Response.json([
          list('l1')
        ])
      }
      return Response.json(
        {
          status: 404,
          title: 'Not Found',
          detail: 'No item.'
        },
        {
          status: 404
        }
      )
    })
    queryClient.setQueryData(shoppingListsQueryOptions().queryKey, [
      list('l1')
    ])
    new QueryObserver(queryClient, {
      ...shoppingListsQueryOptions(),
      staleTime: Number.POSITIVE_INFINITY
    }).subscribe(() => undefined)
    dismissDroppedChanges()
    await send({
      type: 'status',
      listId: 'l1',
      itemId: 'gone',
      status: 'inBasket'
    }).catch(() => undefined)
    await vi.waitFor(() => expect(reads).toBe(1))
    expect(droppedChangesCount()).toBe(1)
    dismissDroppedChanges()
    queryClient.unmount()
  })

  it('makes one notice of several dropped changes in one read', async () => {
    const { queryClient, send } = setup((request) =>
      request.method === 'GET'
        ? Response.json([
            list('l1')
          ])
        : Response.json(
            {
              status: 404,
              title: 'Not Found'
            },
            {
              status: 404
            }
          )
    )
    queryClient.setQueryData(shoppingListsQueryOptions().queryKey, [
      list('l1')
    ])
    dismissDroppedChanges()
    await Promise.all(
      [
        'a',
        'b'
      ].map((itemId) =>
        send({
          type: 'status',
          listId: 'l1',
          itemId,
          status: 'inBasket'
        }).catch(() => undefined)
      )
    )
    // One notice (a flag the page shows once), and it isn't the finish one.
    expect(droppedChangesCount()).toBeGreaterThan(0)
    expect(finishWasDropped()).toBe(false)
    dismissDroppedChanges()
    expect(droppedChangesCount()).toBe(0)
    queryClient.unmount()
  })

  it('says a Handla klart was dropped when the server answers 404, and puts the basket back to buy', async () => {
    const calls: string[] = []
    const inBasket = {
      ...list('l1'),
      items: [
        item('a', 'inBasket'),
        item('b', 'inBasket')
      ]
    }
    const { queryClient, send } = setup((request) => {
      const { pathname } = new URL(request.url)
      calls.push(`${request.method} ${pathname}`)
      if (request.method === 'GET')
        return Response.json([
          inBasket
        ])
      if (pathname.endsWith('/finish'))
        return Response.json(
          {
            status: 404,
            title: 'Not Found'
          },
          {
            status: 404
          }
        )
      return Response.json(item(pathname.split('/')[6], 'toBuy'))
    })
    queryClient.setQueryData(shoppingListsQueryOptions().queryKey, [
      inBasket
    ])
    new QueryObserver(queryClient, {
      ...shoppingListsQueryOptions(),
      staleTime: Number.POSITIVE_INFINITY
    }).subscribe(() => undefined)
    dismissDroppedChanges()
    await send({
      type: 'finish',
      listId: 'l1',
      inBasket: [
        'a',
        'b'
      ],
      forEveryone: false
    }).catch(() => undefined)
    await vi.waitFor(() =>
      expect(calls).toEqual([
        'POST /api/v1/shopping-lists/l1/finish',
        'GET /api/v1/shopping-lists',
        'PUT /api/v1/shopping-lists/l1/items/a/status',
        'PUT /api/v1/shopping-lists/l1/items/b/status',
        'GET /api/v1/shopping-lists'
      ])
    )
    expect(finishWasDropped()).toBe(true)
    dismissDroppedChanges()
    expect(finishWasDropped()).toBe(false)
    queryClient.unmount()
  })
})

describe('Handla klart in airplane mode (#286, #33)', () => {
  afterEach(() => {
    onlineManager.setOnline(true)
  })

  it('sends the ticks in order, then finish, and reads the lists once; nothing is dropped', async () => {
    const calls: string[] = []
    let server = list('l1')
    const { queryClient, send } = setup((request) => {
      const { pathname } = new URL(request.url)
      calls.push(`${request.method} ${pathname}`)
      if (request.method === 'GET')
        return Response.json([
          server
        ])
      if (pathname.endsWith('/finish')) {
        server = {
          ...server,
          items: server.items.filter((it) => it.status !== 'inBasket'),
          finished: false
        }
        return Response.json(server)
      }
      const id = pathname.split('/')[6]
      server = {
        ...server,
        items: server.items.map((it) =>
          it.id === id
            ? {
                ...it,
                status: 'inBasket'
              }
            : it
        )
      }
      return Response.json(server.items.find((it) => it.id === id))
    })
    const key = shoppingListsQueryOptions().queryKey
    queryClient.setQueryData(key, [
      list('l1')
    ])
    new QueryObserver(queryClient, {
      ...shoppingListsQueryOptions(),
      staleTime: Number.POSITIVE_INFINITY
    }).subscribe(() => undefined)
    dismissDroppedChanges()
    onlineManager.setOnline(false)

    const ops: ShoppingOp[] = [
      {
        type: 'status',
        listId: 'l1',
        itemId: 'a',
        status: 'inBasket'
      },
      {
        type: 'status',
        listId: 'l1',
        itemId: 'b',
        status: 'inBasket'
      }
    ]
    const done = ops.map((op) => send(op))
    const { result } = renderHook(() => useFinishShop(), {
      wrapper: ({ children }: { children: ReactNode }) => (
        <QueryClientProvider client={queryClient}>
          {children}
        </QueryClientProvider>
      )
    })
    result.current({
      type: 'finish',
      listId: 'l1',
      inBasket: [
        'a',
        'b'
      ],
      forEveryone: false
    })
    await vi.waitFor(() =>
      expect(
        queryClient
          .getMutationCache()
          .getAll()
          .filter((mutation) => mutation.state.isPaused)
      ).toHaveLength(3)
    )
    // While queued: nothing is sent, and the phone shows the shopped items
    // as gone, as they will be, and the list still has the unbought rest.
    expect(calls).toEqual([])
    const pending = queryClient
      .getMutationCache()
      .getAll()
      .map((mutation) => mutation.state.variables as ShoppingOp)
    const shownWhileQueued = withPendingOps(
      queryClient.getQueryData<ShoppingList[]>(key) ?? [],
      pending
    )
    expect(shownWhileQueued[0].items).toEqual([])

    onlineManager.setOnline(true)
    await Promise.all(done)
    await vi.waitFor(() =>
      expect(calls).toEqual([
        'PUT /api/v1/shopping-lists/l1/items/a/status',
        'PUT /api/v1/shopping-lists/l1/items/b/status',
        'POST /api/v1/shopping-lists/l1/finish',
        'GET /api/v1/shopping-lists'
      ])
    )
    expect(droppedChangesCount()).toBe(0)
    expect(queryClient.getQueryData<ShoppingList[]>(key)?.[0].items).toEqual([])
    queryClient.unmount()
  })
})
