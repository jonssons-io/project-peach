import { ProblemCode } from '@/api/generated/types.gen'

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

/**
 * No answer at all: no signal, or a server that can't be reached. The
 * generated client throws fetch's own `TypeError` then.
 */
export const isNetworkFailure = (error: unknown) => error instanceof TypeError

const PROBLEM_CODES = new Set<string>(Object.values(ProblemCode))

/**
 * Which rule a Problem JSON error broke (#143), e.g. `duplicateName` or
 * `unitInUse`. Undefined when there is none, or one this build doesn't know:
 * the backend may add codes, and an unknown one counts as no code.
 */
export function problemCode(error: unknown): ProblemCode | undefined {
  if (typeof error !== 'object' || error === null || !('code' in error)) {
    return undefined
  }
  const { code } = error
  return typeof code === 'string' && PROBLEM_CODES.has(code)
    ? (code as ProblemCode)
    : undefined
}
