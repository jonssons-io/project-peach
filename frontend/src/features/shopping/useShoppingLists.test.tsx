// @vitest-environment jsdom
// The shopping lists as the shopper sees them, tested through the hook: the
// server is the fetch seam (`client.setConfig({ fetch })`), the push
// connection the fake socket (`setLiveSocketFactory`).
import {
  onlineManager,
  QueryClient,
  QueryClientProvider
} from '@tanstack/react-query'
import { act, cleanup, renderHook } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { registerChangeQueues } from '@/api/change-queue'
import { client } from '@/api/generated/client.gen'
import { type ShoppingList, shoppingChanges } from './api'
import { LIVE_DEBOUNCE_MS, type LiveSocket, setLiveSocketFactory } from './live'
import { LIVE_REFRESH_MS, useShoppingLists } from './useShoppingLists'

let signedIn = true
vi.mock('@clerk/react', () => ({
  useAuth: () => ({
    isSignedIn: signedIn
  }),
  getToken: async () => 'tok'
}))

class FakeSocket implements LiveSocket {
  onopen: (() => void) | null = null
  onmessage: ((event: { data: unknown }) => void) | null = null
  onclose: ((event: { code: number }) => void) | null = null
  onerror: (() => void) | null = null
  closed = false
  close() {
    this.closed = true
  }
  /** A frame from the server, such as a heartbeat. */
  send(type: string) {
    this.onmessage?.({
      data: JSON.stringify({
        type
      })
    })
  }
}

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

/** Item `a` on the server; a sent tick changes it. */
let serverStatus: 'toBuy' | 'inBasket'

const serverLists = (): ShoppingList[] => [
  {
    id: 'l1',
    planId: 'p1',
    kind: 'big',
    shoppingDay: '2026-12-21',
    firstDay: '2026-12-21',
    lastDay: '2026-12-27',
    items: [
      item('a', serverStatus)
    ],
    finished: false,
    stillShopping: []
  }
]

/** Ticks item `a` into the basket. */
const tick = {
  type: 'status',
  listId: 'l1',
  itemId: 'a',
  status: 'inBasket'
} as const

let sockets: FakeSocket[]
let queryClient: QueryClient
/** How many times the lists were read from the server. */
let reads: number
/** While false, a sent change gets no answer: it stays queued. */
let answering: boolean

function mount() {
  return renderHook(() => useShoppingLists(), {
    wrapper: ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    )
  })
}

const flush = () => act(() => vi.advanceTimersByTimeAsync(0))
const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms))

/** Mounts the hook and opens the push connection; counts reads from there. */
async function mountOpen() {
  const view = mount()
  await flush()
  act(() => sockets[0].onopen?.())
  await flush()
  reads = 0
  return view
}

beforeEach(() => {
  vi.useFakeTimers()
  signedIn = true
  sockets = []
  reads = 0
  answering = true
  serverStatus = 'toBuy'
  onlineManager.setOnline(true)
  setLiveSocketFactory(() => {
    const socket = new FakeSocket()
    sockets.push(socket)
    return socket
  })
  client.setConfig({
    baseUrl: 'https://api.test',
    fetch: async (input) => {
      const request = input as Request
      if (request.method === 'GET') {
        reads += 1
        return Response.json(serverLists())
      }
      if (!answering) return new Promise<Response>(() => {})
      serverStatus = 'inBasket'
      return Response.json(item('a', serverStatus))
    }
  })
  queryClient = new QueryClient()
  queryClient.mount()
  registerChangeQueues(queryClient, [
    shoppingChanges
  ])
})

afterEach(() => {
  cleanup()
  queryClient.unmount()
  setLiveSocketFactory(null)
  onlineManager.setOnline(true)
  vi.useRealTimers()
})

describe('useShoppingLists: the lists as shown', () => {
  it('shows a queued change, counts it and says offline until the signal returns', async () => {
    signedIn = false
    const { result } = mount()
    await flush()
    expect(result.current.lists[0].items[0].status).toBe('toBuy')
    expect(result.current.queued).toBe(0)
    expect(result.current.offline).toBe(false)

    await act(async () => onlineManager.setOnline(false))
    void shoppingChanges.add(queryClient, tick)
    await flush()
    expect(result.current.offline).toBe(true)
    expect(result.current.queued).toBe(1)
    expect(result.current.lists[0].items[0].status).toBe('inBasket')

    await act(async () => onlineManager.setOnline(true))
    await flush()
    expect(result.current.offline).toBe(false)
    expect(result.current.queued).toBe(0)
    // Sent, and the server's lists now have it.
    expect(serverStatus).toBe('inBasket')
    expect(result.current.lists[0].items[0].status).toBe('inBasket')
  })

  it('gives the query for loading and errors, and no lists before the first read', () => {
    signedIn = false
    const { result } = mount()
    expect(result.current.query.isPending).toBe(true)
    expect(result.current.lists).toEqual([])
  })
})

describe('useShoppingLists: keeping in step with the other phones', () => {
  it('reads every 10 s until a frame arrives, rests while live, and reads again after a drop', async () => {
    await mountOpen()
    await wait(LIVE_REFRESH_MS)
    expect(reads).toBe(1)

    act(() => sockets[0].send('heartbeat'))
    await wait(3 * LIVE_REFRESH_MS)
    expect(reads).toBe(1)

    act(() =>
      sockets[0].onclose?.({
        code: 1006
      })
    )
    await wait(LIVE_REFRESH_MS)
    expect(reads).toBe(2)
  })

  it('reads when the push says the lists changed', async () => {
    await mountOpen()
    act(() => sockets[0].send('shoppingListsChanged'))
    await wait(LIVE_DEBOUNCE_MS)
    expect(reads).toBe(1)
  })

  it('does not read on a push while a change is still queued', async () => {
    await mountOpen()
    answering = false
    void shoppingChanges.add(queryClient, tick)
    await flush()
    act(() => sockets[0].send('shoppingListsChanged'))
    await wait(LIVE_DEBOUNCE_MS)
    expect(reads).toBe(0)
  })

  it('reads when the tab becomes visible and when the signal returns', async () => {
    await mountOpen()
    act(() => {
      document.dispatchEvent(new Event('visibilitychange'))
    })
    await flush()
    expect(reads).toBe(1)
    act(() => {
      window.dispatchEvent(new Event('online'))
    })
    await flush()
    expect(reads).toBe(2)
  })

  it('opens no push connection while signed out, and closes it on sign-out', async () => {
    signedIn = false
    const view = mount()
    await flush()
    expect(sockets).toHaveLength(0)
    signedIn = true
    view.rerender()
    await flush()
    expect(sockets).toHaveLength(1)
    signedIn = false
    view.rerender()
    await flush()
    expect(sockets[0].closed).toBe(true)
  })

  it('opens no push connection while offline, and closes it when the signal goes', async () => {
    onlineManager.setOnline(false)
    mount()
    await flush()
    expect(sockets).toHaveLength(0)
    await act(async () => onlineManager.setOnline(true))
    await flush()
    expect(sockets).toHaveLength(1)
    await act(async () => onlineManager.setOnline(false))
    expect(sockets[0].closed).toBe(true)
  })
})
