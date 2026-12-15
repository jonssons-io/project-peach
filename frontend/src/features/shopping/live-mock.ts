// The push for VITE_MOCK_API: a fake socket, so the live path can be tried
// without the backend. Not translated, not shipped (imported dynamically).
import { type LiveSocket, setLiveSocketFactory } from './live'

const sockets = new Set<FakeSocket>()

class FakeSocket implements LiveSocket {
  onopen: (() => void) | null = null
  onmessage: ((event: { data: unknown }) => void) | null = null
  onclose: ((event: { code: number }) => void) | null = null
  onerror: (() => void) | null = null
  private heartbeat: ReturnType<typeof setInterval> | undefined
  private closed = false

  constructor() {
    sockets.add(this)
    setTimeout(() => {
      if (this.closed) return
      this.onopen?.()
      this.heartbeat = setInterval(() => this.send('heartbeat'), 25_000)
    }, 100)
  }

  send(type: string): void {
    if (!this.closed)
      this.onmessage?.({
        data: JSON.stringify({
          type
        })
      })
  }

  close(code = 1000): void {
    if (this.closed) return
    this.closed = true
    clearInterval(this.heartbeat)
    sockets.delete(this)
    this.onclose?.({
      code
    })
  }
}

/** Tells every open fake socket that the lists changed. */
export function pushShoppingChanged(): void {
  for (const socket of sockets) socket.send('shoppingListsChanged')
}

/** Closes every open fake socket, as a dropped connection (1006). */
export function dropLiveSockets(code = 1006): void {
  for (const socket of [
    ...sockets
  ])
    socket.close(code)
}

export function enableMockLive(): void {
  setLiveSocketFactory(() => new FakeSocket())
  // For trying it by hand: peachMockLive.push(), .drop(), .drop(4000).
  ;(window as unknown as Record<string, unknown>).peachMockLive = {
    push: pushShoppingChanged,
    drop: dropLiveSockets
  }
}
