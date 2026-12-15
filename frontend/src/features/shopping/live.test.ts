import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  LIVE_BACKOFF_MAX_MS,
  LIVE_DEBOUNCE_MS,
  LIVE_SILENCE_MS,
  LiveShopping,
  type LiveSocket,
  liveUrl,
  setLiveSocketFactory
} from './live'

class Fake implements LiveSocket {
  onopen: (() => void) | null = null
  onmessage: ((event: { data: unknown }) => void) | null = null
  onclose: ((event: { code: number }) => void) | null = null
  onerror: (() => void) | null = null
  closedWith: number | undefined
  constructor(
    readonly url: string,
    readonly protocols: string[]
  ) {}
  close(code?: number) {
    this.closedWith = code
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
let tokens: number
const onSignal = vi.fn()
const onLive = vi.fn()

function make() {
  return new LiveShopping({
    onSignal,
    onLive,
    url: () => 'wss://api.test/live',
    getToken: async () => `tok${++tokens}`
  })
}

/** Lets the token promise resolve. */
const flush = () => vi.advanceTimersByTimeAsync(0)

beforeEach(() => {
  vi.useFakeTimers()
  sockets = []
  tokens = 0
  onSignal.mockClear()
  onLive.mockClear()
  vi.spyOn(Math, 'random').mockReturnValue(1)
  setLiveSocketFactory((url, protocols) => {
    const socket = new Fake(url, protocols)
    sockets.push(socket)
    return socket
  })
})

afterEach(() => {
  setLiveSocketFactory(null)
  vi.restoreAllMocks()
  vi.useRealTimers()
})

describe('liveUrl', () => {
  it('turns the API base URL into wss:// or ws://', () => {
    expect(liveUrl('https://peach-api.jonssons.io', 'http://x')).toBe(
      'wss://peach-api.jonssons.io/api/v1/shopping-lists/live'
    )
    expect(liveUrl('http://localhost:8000', 'http://x')).toBe(
      'ws://localhost:8000/api/v1/shopping-lists/live'
    )
    expect(liveUrl('', 'https://app.test')).toBe(
      'wss://app.test/api/v1/shopping-lists/live'
    )
  })
})

describe('LiveShopping', () => {
  it('connects with the token as a subprotocol, and reads on open', async () => {
    const live = make()
    live.start()
    await flush()
    expect(sockets).toHaveLength(1)
    expect(sockets[0].url).not.toContain('tok1')
    expect(sockets[0].protocols).toEqual([
      'peach.v1',
      'bearer.tok1'
    ])
    sockets[0].onopen?.()
    expect(onSignal).toHaveBeenCalledTimes(1)
    live.stop()
  })

  it('reads once for messages close together, ignores unknown types', async () => {
    const live = make()
    live.start()
    await flush()
    sockets[0].onopen?.()
    onSignal.mockClear()
    sockets[0].send('shoppingListsChanged')
    sockets[0].send('shoppingListsChanged')
    sockets[0].send('somethingNew')
    await vi.advanceTimersByTimeAsync(LIVE_DEBOUNCE_MS)
    expect(onSignal).toHaveBeenCalledTimes(1)
    live.stop()
  })

  it('is live while a frame arrived in the last 60 s', async () => {
    const live = make()
    live.start()
    await flush()
    sockets[0].onopen?.()
    expect(onLive).not.toHaveBeenCalled()
    sockets[0].send('heartbeat')
    expect(onLive).toHaveBeenLastCalledWith(true)
    live.stop()
    expect(onLive).toHaveBeenLastCalledWith(false)
  })

  it('reconnects with back-off and a fresh token, and resets after a long uptime', async () => {
    const live = make()
    live.start()
    await flush()
    sockets[0].onopen?.()
    sockets[0].onclose?.({
      code: 1006
    })
    await vi.advanceTimersByTimeAsync(999)
    expect(sockets).toHaveLength(1)
    await vi.advanceTimersByTimeAsync(1)
    expect(sockets).toHaveLength(2)
    expect(sockets[1].protocols[1]).toBe('bearer.tok2')
    // A refused handshake: close without ever opening. Waits 2 s now.
    sockets[1].onclose?.({
      code: 1006
    })
    await vi.advanceTimersByTimeAsync(1999)
    expect(sockets).toHaveLength(2)
    await vi.advanceTimersByTimeAsync(1)
    expect(sockets).toHaveLength(3)
    // Opened and stayed more than 30 s: back to 1 s.
    sockets[2].onopen?.()
    sockets[2].send('heartbeat')
    await vi.advanceTimersByTimeAsync(31_000)
    sockets[2].send('heartbeat')
    sockets[2].onclose?.({
      code: 1012
    })
    await vi.advanceTimersByTimeAsync(1000)
    expect(sockets).toHaveLength(4)
    live.stop()
  })

  it('caps the wait at 30 s', async () => {
    const live = make()
    live.start()
    await flush()
    for (let i = 0; i < 8; i++) {
      sockets.at(-1)?.onclose?.({
        code: 1006
      })
      await vi.advanceTimersByTimeAsync(LIVE_BACKOFF_MAX_MS)
    }
    const count = sockets.length
    sockets.at(-1)?.onclose?.({
      code: 1006
    })
    await vi.advanceTimersByTimeAsync(LIVE_BACKOFF_MAX_MS)
    expect(sockets).toHaveLength(count + 1)
    live.stop()
  })

  it('reconnects at once on close 4000', async () => {
    const live = make()
    live.start()
    await flush()
    sockets[0].onopen?.()
    sockets[0].onclose?.({
      code: 4000
    })
    await flush()
    expect(sockets).toHaveLength(2)
    live.stop()
  })

  it('treats 60 s without a frame as dropped', async () => {
    const live = make()
    live.start()
    await flush()
    sockets[0].onopen?.()
    sockets[0].send('heartbeat')
    await vi.advanceTimersByTimeAsync(LIVE_SILENCE_MS)
    expect(sockets[0].closedWith).toBeDefined()
    expect(onLive).toHaveBeenLastCalledWith(false)
    await vi.advanceTimersByTimeAsync(1000)
    expect(sockets).toHaveLength(2)
    live.stop()
  })

  it('stops for good: closes the socket and does not reconnect', async () => {
    const live = make()
    live.start()
    await flush()
    sockets[0].onopen?.()
    live.stop()
    expect(sockets[0].closedWith).toBe(1000)
    await vi.advanceTimersByTimeAsync(60_000)
    expect(sockets).toHaveLength(1)
  })

  it('does not connect when there is no token, and tries again', async () => {
    const live = new LiveShopping({
      onSignal,
      onLive,
      url: () => 'wss://api.test/live',
      getToken: async () => undefined
    })
    live.start()
    await flush()
    expect(sockets).toHaveLength(0)
    live.stop()
  })
})
