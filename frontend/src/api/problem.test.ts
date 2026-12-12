import { describe, expect, it } from 'vitest'
import { isConflict, problemCode, problemStatus } from './problem'

describe('problemStatus', () => {
  it('reads the status of a Problem JSON body', () => {
    expect(
      problemStatus({
        status: 409,
        title: 'Conflict',
        detail: 'An ingredient named Bacon already exists'
      })
    ).toBe(409)
  })

  it('is undefined for anything else', () => {
    expect(problemStatus(new TypeError('Failed to fetch'))).toBeUndefined()
    expect(problemStatus('Bad Gateway')).toBeUndefined()
    expect(problemStatus(null)).toBeUndefined()
    expect(
      problemStatus({
        status: '409'
      })
    ).toBeUndefined()
  })
})

describe('isConflict', () => {
  it('is true only for a 409', () => {
    expect(
      isConflict({
        status: 409
      })
    ).toBe(true)
    expect(
      isConflict({
        status: 422
      })
    ).toBe(false)
  })
})

describe('problemCode', () => {
  it('reads a known code from the Problem JSON', () => {
    expect(
      problemCode({
        status: 409,
        code: 'unitInUse'
      })
    ).toBe('unitInUse')
  })

  it('treats a missing or unknown code as no code', () => {
    expect(
      problemCode({
        status: 409
      })
    ).toBeUndefined()
    expect(
      problemCode({
        status: 409,
        code: 'somethingNew'
      })
    ).toBeUndefined()
    expect(problemCode(new TypeError('Failed to fetch'))).toBeUndefined()
    expect(problemCode(null)).toBeUndefined()
  })
})
