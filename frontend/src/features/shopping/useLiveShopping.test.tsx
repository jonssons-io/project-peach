// @vitest-environment jsdom
import { onlineManager, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, render } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { getContext } from '@/integrations/tanstack-query/root-provider'
import { SHOPPING_QUEUE } from './api'
import { LIVE_DEBOUNCE_MS, type LiveSocket, setLiveSocketFactory } from './live'
import { useLiveShopping } from './useLiveShopping'

let signedIn = true
vi.mock('@clerk/react', () => ({
  useAuth: () => ({
    isSignedIn: signedIn
  }),
  getToken: async () => 'tok'
}))

class Fake implements LiveSocket {
  onopen: (() => void) | null = null
  onmessage: ((event: { data: unknown }) => void) | null = null
  onclose: ((event: { code: number }) => void) | null = null
  onerror: (() => void) | null = null
  closed = false
  close() {
    this.closed = true
  }
  send(type: string) {
    this.onmessage?.({
      data: JSON.stringify({
        type
      })
    })
  }
}

let sockets: Fake[]
let live: boolean
let queryClient: ReturnType<typeof getContext>['queryClient']

function Probe() {
  live = useLiveShopping()
  return null
}

function mount() {
  return render(
    <QueryClientProvider client={queryClient}>
      <Probe />
    </QueryClientProvider>
  )
}

const flush = () => act(() => vi.advanceTimersByTimeAsync(0))

beforeEach(() => {
  vi.useFakeTimers()
  signedIn = true
  sockets = []
  queryClient = getContext().queryClient
  setLiveSocketFactory(() => {
    const socket = new Fake()
    sockets.push(socket)
    return socket
  })
  onlineManager.setOnline(true)
})

afterEach(() => {
  cleanup()
  setLiveSocketFactory(null)
  vi.useRealTimers()
})

describe('useLiveShopping', () => {
  it('connects, refetches on open and on a message, and rests the polling', async () => {
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    mount()
    await flush()
    expect(sockets).toHaveLength(1)
    act(() => sockets[0].onopen?.())
    expect(invalidate).toHaveBeenCalledTimes(1)
    expect(live).toBe(false)
    act(() => sockets[0].send('heartbeat'))
    expect(live).toBe(true)
    act(() => sockets[0].send('shoppingListsChanged'))
    await act(() => vi.advanceTimersByTimeAsync(LIVE_DEBOUNCE_MS))
    expect(invalidate).toHaveBeenCalledTimes(2)
  })

  it('polls again when the connection drops', async () => {
    mount()
    await flush()
    act(() => sockets[0].onopen?.())
    act(() => sockets[0].send('heartbeat'))
    expect(live).toBe(true)
    act(() =>
      sockets[0].onclose?.({
        code: 1006
      })
    )
    expect(live).toBe(false)
  })

  it('defers the refetch while the offline queue has changes', async () => {
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    // A change waiting for signal, in the shopping queue.
    queryClient
      .getMutationCache()
      .build(queryClient, {
        scope: SHOPPING_QUEUE,
        mutationFn: () => new Promise(() => {})
      })
      .execute(undefined)
      .catch(() => undefined)
    mount()
    await flush()
    act(() => sockets[0].onopen?.())
    act(() => sockets[0].send('shoppingListsChanged'))
    await act(() => vi.advanceTimersByTimeAsync(LIVE_DEBOUNCE_MS))
    expect(invalidate).not.toHaveBeenCalled()
  })

  it('refetches when the tab becomes visible and when the signal returns', async () => {
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
    mount()
    await flush()
    act(() => sockets[0].onopen?.())
    invalidate.mockClear()
    act(() => {
      document.dispatchEvent(new Event('visibilitychange'))
    })
    expect(invalidate).toHaveBeenCalledTimes(1)
    act(() => {
      window.dispatchEvent(new Event('online'))
    })
    expect(invalidate).toHaveBeenCalledTimes(2)
  })

  it('opens no socket when signed out, and closes it on sign-out', async () => {
    signedIn = false
    const view = mount()
    await flush()
    expect(sockets).toHaveLength(0)
    signedIn = true
    view.rerender(
      <QueryClientProvider client={queryClient}>
        <Probe />
      </QueryClientProvider>
    )
    await flush()
    expect(sockets).toHaveLength(1)
    signedIn = false
    view.rerender(
      <QueryClientProvider client={queryClient}>
        <Probe />
      </QueryClientProvider>
    )
    await flush()
    expect(sockets[0].closed).toBe(true)
  })

  it('opens no socket while offline, and closes it when the signal goes', async () => {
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
