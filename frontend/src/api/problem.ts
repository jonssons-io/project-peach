/**
 * The HTTP status of an error the generated client threw. With
 * `throwOnError` it throws the response's Problem JSON body (RFC 9457),
 * whose `status` is the HTTP status code. Undefined for anything else, such
 * as a network error.
 */
export function problemStatus(error: unknown): number | undefined {
  if (typeof error !== 'object' || error === null || !('status' in error)) {
    return undefined
  }
  return typeof error.status === 'number' ? error.status : undefined
}

/**
 * A 409: the request conflicts with what the household already has, e.g. a
 * duplicate name or removing something that is still in use.
 */
export const isConflict = (error: unknown) => problemStatus(error) === 409
