// Live updates for the shopping lists (#238, contract: `openLiveShopping` in
// backend/openapi/peach.yaml, backend #237).
//
// The generated `openLiveShopping` is a plain GET that answers 426 or 501 and
// must not be called: a WebSocket can't be described in OpenAPI, so the socket
// is built by hand here. The push is only a hint ("the lists changed"); the
// lists are then read as usual, so a client must work without it.

import { API_BASE_URL, clerkSessionToken } from '@/api/client-config'

/** The path of the WebSocket, as the contract has it. */
export const LIVE_PATH = '/api/v1/shopping-lists/live'

/** No frame (message or heartbeat) for this long: the connection is dropped. */
export const LIVE_SILENCE_MS = 60_000
/** First wait before reconnecting; doubles up to LIVE_BACKOFF_MAX_MS. */
export const LIVE_BACKOFF_MIN_MS = 1_000
export const LIVE_BACKOFF_MAX_MS = 30_000
/** A connection that stayed open this long starts the back-off over. */
export const LIVE_STABLE_MS = 30_000
/** Messages that come close together are one read. */
export const LIVE_DEBOUNCE_MS = 250

/** The server asks for a new connection (it lives at most one hour). */
const CLOSE_RECONNECT = 4000

/** What is used of a browser WebSocket; the mock implements the same. */
export type LiveSocket = {
  onopen: (() => void) | null
  onmessage: ((event: { data: unknown }) => void) | null
  onclose: ((event: { code: number }) => void) | null
  onerror: (() => void) | null
  close: (code?: number) => void
}

export type LiveSocketFactory = (url: string, protocols: string[]) => LiveSocket

// A browser WebSocket has the same handlers, with an event argument we don't use.
const browserSocket: LiveSocketFactory = (url, protocols) =>
  new WebSocket(url, protocols) as unknown as LiveSocket

let socketFactory: LiveSocketFactory = browserSocket

/** Swaps the socket, for the mock push (VITE_MOCK_API) and for tests. */
export function setLiveSocketFactory(factory: LiveSocketFactory | null): void {
  socketFactory = factory ?? browserSocket
}

/**
 * `wss://` (or `ws://` for a local backend) on the API host. With no base URL
 * the page's own origin is used.
 */
export function liveUrl(
  base: string = API_BASE_URL,
  origin: string = window.location.origin
): string {
  const url = new URL(LIVE_PATH, base || origin)
  url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
  return url.toString()
}

export type LiveOptions = {
  /** Called after every open and every (debounced) shoppingListsChanged. */
  onSignal: () => void
  /** Called when "a frame arrived in the last 60 s" starts or stops being true. */
  onLive: (live: boolean) => void
  /** A fresh token for every connect. */
  getToken?: () => Promise<string | undefined>
  url?: () => string
}

/**
 * One push connection: opens, reconnects with back-off, and treats 60 s of
 * silence as dropped. `onLive(true)` is called while a frame arrived in the
 * last 60 s, which is when the polling may rest.
 */
export class LiveShopping {
  private socket: LiveSocket | null = null
  private running = false
  private generation = 0
  private attempt = 0
  private openedAt = 0
  private lastFrameAt = 0
  private live = false
  private reconnectTimer: ReturnType<typeof setTimeout> | undefined
  private silenceTimer: ReturnType<typeof setTimeout> | undefined
  private debounceTimer: ReturnType<typeof setTimeout> | undefined

  constructor(private readonly options: LiveOptions) {}

  start(): void {
    if (this.running) return
    this.running = true
    this.attempt = 0
    void this.connect()
  }

  /** Closes the socket and stops reconnecting (sign-out, offline, page left). */
  stop(): void {
    this.running = false
    this.generation += 1
    this.dropSocket(1000)
    clearTimeout(this.reconnectTimer)
    clearTimeout(this.debounceTimer)
    this.setLive(false)
  }

  /**
   * For when the tab comes back: timers sleep in the background, so the
   * silence is checked against the clock.
   */
  check(): void {
    if (
      this.running &&
      this.socket &&
      Date.now() - this.lastFrameAt >= LIVE_SILENCE_MS
    ) {
      this.dropped()
    }
  }

  private setLive(live: boolean): void {
    if (this.live === live) return
    this.live = live
    this.options.onLive(live)
  }

  private async connect(): Promise<void> {
    const generation = ++this.generation
    let token: string | undefined
    try {
      token = await (this.options.getToken ?? clerkSessionToken)()
    } catch {
      token = undefined
    }
    if (generation !== this.generation || !this.running) return
    if (!token) {
      this.scheduleReconnect(false)
      return
    }
    let socket: LiveSocket
    try {
      // The token travels as a subprotocol, never in the address.
      socket = socketFactory((this.options.url ?? liveUrl)(), [
        'peach.v1',
        `bearer.${token}`
      ])
    } catch {
      this.scheduleReconnect(false)
      return
    }
    this.socket = socket
    socket.onopen = () => {
      if (this.socket !== socket) return
      this.openedAt = Date.now()
      this.lastFrameAt = this.openedAt
      this.armSilence()
      // Reads what changed while there was no connection.
      this.options.onSignal()
    }
    socket.onmessage = (event) => {
      if (this.socket !== socket) return
      this.frame(event.data)
    }
    socket.onerror = () => {
      // A refused handshake is only close 1006 in a browser: handled there.
    }
    socket.onclose = (event) => {
      if (this.socket !== socket) return
      this.socket = null
      clearTimeout(this.silenceTimer)
      this.setLive(false)
      if (!this.running) return
      if (event.code === CLOSE_RECONNECT) {
        // At once, without waiting, with a new token.
        this.attempt = 0
        void this.connect()
        return
      }
      this.scheduleReconnect(Date.now() - this.openedAt > LIVE_STABLE_MS)
    }
  }

  private frame(data: unknown): void {
    this.lastFrameAt = Date.now()
    this.armSilence()
    this.setLive(true)
    let type: unknown
    try {
      type = JSON.parse(String(data))?.type
    } catch {
      return
    }
    // Heartbeats and types we don't know only show that it's alive.
    if (type !== 'shoppingListsChanged') return
    clearTimeout(this.debounceTimer)
    this.debounceTimer = setTimeout(this.options.onSignal, LIVE_DEBOUNCE_MS)
  }

  private armSilence(): void {
    clearTimeout(this.silenceTimer)
    this.silenceTimer = setTimeout(() => this.dropped(), LIVE_SILENCE_MS)
  }

  /** 60 s without a frame: close, and reconnect with the back-off. */
  private dropped(): void {
    this.dropSocket(1000)
    this.setLive(false)
    this.scheduleReconnect(false)
  }

  private dropSocket(code: number): void {
    const socket = this.socket
    this.socket = null
    clearTimeout(this.silenceTimer)
    if (!socket) return
    socket.onopen = socket.onmessage = socket.onclose = socket.onerror = null
    try {
      socket.close(code)
    } catch {
      // Already closed.
    }
  }

  private scheduleReconnect(wasStable: boolean): void {
    if (!this.running) return
    if (wasStable) this.attempt = 0
    const base = Math.min(
      LIVE_BACKOFF_MAX_MS,
      LIVE_BACKOFF_MIN_MS * 2 ** this.attempt
    )
    this.attempt += 1
    // Jitter: between half and all of the wait.
    const delay = base * (0.5 + Math.random() / 2)
    clearTimeout(this.reconnectTimer)
    this.reconnectTimer = setTimeout(() => void this.connect(), delay)
  }
}
