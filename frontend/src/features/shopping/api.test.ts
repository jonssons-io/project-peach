import { onlineManager, QueryClient } from '@tanstack/react-query'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { client } from '@/api/generated/client.gen'
import {
  dropQueuedTicks,
  registerShoppingMutations,
  SHOPPING_OP_KEY,
  type ShoppingOp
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

describe('Handla klart (#168)', () => {
  afterEach(() => {
    onlineManager.setOnline(true)
  })

  it('drops the unsent ticks into that basket and sends the rest, then the basket', async () => {
    const sent: string[] = []
    client.setConfig({
      baseUrl: 'https://api.test',
      fetch: vi.fn<typeof fetch>(async (input) => {
        const request = input as Request
        const body = request.body ? await request.json() : {}
        sent.push(
          `${request.method} ${new URL(request.url).pathname} ${JSON.stringify(body)}`
        )
        return Response.json({})
      })
    })
    const queryClient = new QueryClient()
    queryClient.mount()
    registerShoppingMutations(queryClient)
    onlineManager.setOnline(false)
    const send = (op: ShoppingOp) => {
      void queryClient
        .getMutationCache()
        .build(queryClient, {
          mutationKey: SHOPPING_OP_KEY
        })
        .execute(op)
    }

    send({
      type: 'status',
      listId: 'l1',
      itemId: 'i1',
      status: 'inBasket'
    })
    send({
      type: 'status',
      listId: 'l1',
      itemId: 'i2',
      status: 'toBuy'
    })
    send({
      type: 'status',
      listId: 'l2',
      itemId: 'i3',
      status: 'inBasket'
    })
    await vi.waitFor(() =>
      expect(
        queryClient
          .getMutationCache()
          .getAll()
          .filter((mutation) => mutation.state.isPaused)
      ).toHaveLength(3)
    )
    dropQueuedTicks(queryClient, 'l1')
    send({
      type: 'finish',
      listId: 'l1',
      inBasket: [
        'i1'
      ],
      forEveryone: false,
      by: 'me'
    })

    onlineManager.setOnline(true)
    await vi.waitFor(() => expect(sent).toHaveLength(3))
    expect(sent).toEqual([
      'PUT /api/v1/shopping-lists/l1/items/i2/status {"status":"toBuy"}',
      'PUT /api/v1/shopping-lists/l2/items/i3/status {"status":"inBasket"}',
      'POST /api/v1/shopping-lists/l1/finish {"inBasket":["i1"],"forEveryone":false}'
    ])
    queryClient.unmount()
  })
})
