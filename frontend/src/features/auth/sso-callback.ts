import { useEffect, useState } from 'react'

/**
 * Whether Clerk is finishing a Google sign-in on this page: with hash
 * routing, Google sends the user back to `/sign-in#/sso-callback`. Clerk's
 * card then only shows a spinner, so the page shows its own instead.
 */
export function isSsoCallback(hash: string): boolean {
  return hash.startsWith('#/sso-callback')
}

export function useIsSsoCallback(): boolean {
  const [callback, setCallback] = useState(() =>
    isSsoCallback(window.location.hash)
  )
  useEffect(() => {
    const onHashChange = () => setCallback(isSsoCallback(window.location.hash))
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [])
  return callback
}
