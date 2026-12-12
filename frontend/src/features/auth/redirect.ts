/**
 * Where to go after signing in, from the `redirect` search parameter, e.g. a
 * join link opened while signed out (#148). Only a path in this app is
 * accepted, never another site.
 */
export function safeRedirect(value: unknown): string | undefined {
  if (typeof value !== 'string') return undefined
  if (
    !value.startsWith('/') ||
    value.startsWith('//') ||
    value.includes('\\')
  ) {
    return undefined
  }
  return value
}

export type RedirectSearch = {
  redirect?: string
}

export function validateRedirectSearch(
  search: Record<string, unknown>
): RedirectSearch {
  const redirect = safeRedirect(search.redirect)
  return redirect
    ? {
        redirect
      }
    : {}
}
