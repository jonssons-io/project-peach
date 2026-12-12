// The token of a join link being opened (#148). Links look like
// `/join#<token>`: the fragment never reaches a server, so the token isn't in
// the web host's logs or in the `Referer` of the page's requests.
//
// Signing in leaves the page (Google and back), so the token waits in
// sessionStorage: it stays in this tab only and is gone when the tab closes.
// Once read, it's taken out of the address bar too.

const STORAGE_KEY = 'peach.join-token'

/** The token in a fragment like `#abc` or `abc`, or null when there's none. */
export function tokenFromHash(hash: string): string | null {
  const raw = hash.startsWith('#') ? hash.slice(1) : hash
  if (!raw) return null
  try {
    return decodeURIComponent(raw)
  } catch {
    return raw
  }
}

/** Keeps the token from the link's fragment, if it has one, for this tab. */
export function rememberJoinToken(hash: string): void {
  const token = tokenFromHash(hash)
  if (!token) return
  try {
    sessionStorage.setItem(STORAGE_KEY, token)
  } catch {
    // No storage: the token is read straight from the address instead.
  }
}

/** The token of the link being opened in this tab, or null. */
export function pendingJoinToken(hash = window.location.hash): string | null {
  const fromHash = tokenFromHash(hash)
  if (fromHash) return fromHash
  try {
    return sessionStorage.getItem(STORAGE_KEY)
  } catch {
    return null
  }
}

/** Forgets the token, once the link is used or declined. */
export function forgetJoinToken(): void {
  try {
    sessionStorage.removeItem(STORAGE_KEY)
  } catch {
    // Nothing kept.
  }
}

/** Takes the token out of the address bar, keeping the page. */
export function clearTokenFromAddress(): void {
  if (!window.location.hash) return
  window.history.replaceState(
    window.history.state,
    '',
    window.location.pathname + window.location.search
  )
}
