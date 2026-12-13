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
  return failureCount < NETWORK_RETRIES && error instanceof TypeError
}
