// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest'
import {
  forgetJoinToken,
  pendingJoinToken,
  rememberJoinToken,
  tokenFromHash
} from './join-token'

afterEach(() => {
  sessionStorage.clear()
})

describe('tokenFromHash', () => {
  it('reads the token after the #', () => {
    expect(tokenFromHash('#abc_-1')).toBe('abc_-1')
    expect(tokenFromHash('abc')).toBe('abc')
  })

  it('is null without a token', () => {
    expect(tokenFromHash('')).toBeNull()
    expect(tokenFromHash('#')).toBeNull()
  })

  it('keeps a token it cannot decode as it is', () => {
    expect(tokenFromHash('#%E0')).toBe('%E0')
  })
})

describe('the pending token', () => {
  it('comes from the address first', () => {
    rememberJoinToken('#old')
    expect(pendingJoinToken('#new')).toBe('new')
  })

  it('is remembered across signing in, when the fragment is gone', () => {
    rememberJoinToken('#abc')
    expect(pendingJoinToken('')).toBe('abc')
  })

  it('is forgotten once used', () => {
    rememberJoinToken('#abc')
    forgetJoinToken()
    expect(pendingJoinToken('')).toBeNull()
  })

  it('is not overwritten by an address without a token', () => {
    rememberJoinToken('#abc')
    rememberJoinToken('')
    expect(pendingJoinToken('')).toBe('abc')
  })
})
