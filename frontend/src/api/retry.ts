import { isNetworkFailure, problemStatus } from './problem'

/**
 * How many times a query is tried again after a network failure (a dropped
 * signal, a server that can't be reached) before the screen shows its error
 * state.
 */
export const NETWORK_RETRIES = 2

/**
 * The default `retry` for queries (#226). Only a network failure is worth
 * trying again: the generated client throws a `TypeError` then, but the
 * server's own answer (404, 405 and 501 for an endpoint that isn't built yet,
 * a 500, a 422) as its response body, and asking again gets the same
 * answer. Trying those again three times with growing waits kept a screen on
 * "Laddar…" for about seven seconds, and for as long as a hidden tab pauses
 * the retries; now a screen shows its error and "Försök igen" at once.
 */
export function retryNetworkFailure(
  failureCount: number,
  error: unknown
): boolean {
  return failureCount < NETWORK_RETRIES && isNetworkFailure(error)
}

/** How many times a queued change is tried again after a network failure. */
export const CHANGE_RETRIES = 5

/**
 * The `retry` for a queued change (#314). A change waits on the phone rather
 * than be lost: a failure without an answer from the server (a dropped
 * signal, a tunnel that answers an HTML page) is tried again, and so is a
 * 401/403, which a token that expired while offline answers until Clerk has
 * a new one. Any other answer from the server (a 404 for an item that is
 * gone, a 422, a 500) is final.
 */
export function retryQueuedChange(
  failureCount: number,
  error: unknown
): boolean {
  const status = problemStatus(error)
  if (status === 401 || status === 403) return true
  return failureCount < CHANGE_RETRIES && status === undefined
}
