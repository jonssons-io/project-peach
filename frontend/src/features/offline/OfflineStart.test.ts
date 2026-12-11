import { describe, expect, it } from 'vitest'
import { startMode } from './OfflineStart'

const loading = {
  loaded: false,
  status: 'loading'
}
const failed = {
  loaded: false,
  status: 'error'
}

describe('startMode', () => {
  it('runs as usual once Clerk has loaded', () => {
    expect(
      startMode(
        {
          loaded: true,
          status: 'ready'
        },
        true,
        true
      )
    ).toBe('clerk')
  })

  it('waits for Clerk at first', () => {
    expect(startMode(loading, false, true)).toBe('waiting')
  })

  it('opens the saved lists when Clerk is slow or offline', () => {
    expect(startMode(loading, true, true)).toBe('offline')
  })

  it('opens the saved lists at once when Clerk fails', () => {
    expect(startMode(failed, false, true)).toBe('offline')
  })

  it('keeps waiting without saved lists', () => {
    expect(startMode(loading, true, false)).toBe('waiting')
  })

  it('says it failed without saved lists', () => {
    expect(startMode(failed, true, false)).toBe('failed')
  })
})
