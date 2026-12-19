import { describe, expect, it } from 'vitest'
import {
  CHANGE_RETRIES,
  NETWORK_RETRIES,
  retryNetworkFailure,
  retryQueuedChange
} from './retry'

describe('retryNetworkFailure', () => {
  it('tries a network failure again a couple of times', () => {
    const error = new TypeError('Failed to fetch')
    expect(retryNetworkFailure(0, error)).toBe(true)
    expect(retryNetworkFailure(NETWORK_RETRIES - 1, error)).toBe(true)
    expect(retryNetworkFailure(NETWORK_RETRIES, error)).toBe(false)
  })

  it.each([
    404,
    405,
    501,
    500
  ])("doesn't try the server's own %i answer again", (status) => {
    expect(
      retryNetworkFailure(0, {
        status,
        title: 'Not Found'
      })
    ).toBe(false)
  })

  it("doesn't try a body that isn't JSON again", () => {
    expect(retryNetworkFailure(0, new SyntaxError('Unexpected token'))).toBe(
      false
    )
  })
})

describe('retryQueuedChange', () => {
  it('tries a failure without an answer from the server again a few times', () => {
    for (const error of [
      new TypeError('Failed to fetch'),
      'Bad Gateway'
    ]) {
      expect(retryQueuedChange(CHANGE_RETRIES - 1, error)).toBe(true)
      expect(retryQueuedChange(CHANGE_RETRIES, error)).toBe(false)
    }
  })

  it.each([
    404,
    409,
    422,
    500
  ])("doesn't try the server's own %i answer again", (status) => {
    expect(
      retryQueuedChange(0, {
        status,
        title: 'Problem'
      })
    ).toBe(false)
  })
})
