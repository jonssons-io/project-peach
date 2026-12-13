import { describe, expect, it } from 'vitest'
import { safeRedirect } from './redirect'

describe('safeRedirect', () => {
  it('accepts a path in the app', () => {
    expect(safeRedirect('/join/abc')).toBe('/join/abc')
  })

  it('refuses other sites and odd values', () => {
    expect(safeRedirect('https://evil.example')).toBeUndefined()
    expect(safeRedirect('//evil.example')).toBeUndefined()
    expect(safeRedirect('/\\evil.example')).toBeUndefined()
    expect(safeRedirect(42)).toBeUndefined()
  })
})
