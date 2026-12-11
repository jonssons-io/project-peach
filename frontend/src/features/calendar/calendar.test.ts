import { describe, expect, it } from 'vitest'
import { hasCalendarScopes } from './access'
import { CALENDAR_SCOPES, EVENT_COLORS, isEventColorId } from './api'
import { createCalendarMockHandler, seedCalendars } from './mock-api'

describe('hasCalendarScopes', () => {
  it('needs every calendar scope', () => {
    expect(hasCalendarScopes(undefined)).toBe(false)
    expect(hasCalendarScopes('openid email profile')).toBe(false)
    expect(hasCalendarScopes(`email ${CALENDAR_SCOPES[0]}`)).toBe(false)
    expect(hasCalendarScopes(`email ${CALENDAR_SCOPES.join(' ')}`)).toBe(true)
  })
})

describe('event colours', () => {
  it("are Google's eleven, by id", () => {
    expect(EVENT_COLORS.map((color) => color.id)).toEqual(
      Array.from(
        {
          length: 11
        },
        (_, i) => String(i + 1)
      )
    )
    expect(isEventColorId('6')).toBe(true)
    expect(isEventColorId('12')).toBe(false)
  })
})

describe('calendar mock', () => {
  const request = () => new Request('http://api.test/api/v1/calendars')

  it('refuses a member without calendar access', async () => {
    const handle = createCalendarMockHandler({
      hasAccess: () => false
    })
    expect((await handle(request()))?.status).toBe(403)
  })

  it('lists the calendars once access is granted', async () => {
    const handle = createCalendarMockHandler({
      hasAccess: () => true
    })
    const response = await handle(request())
    expect(await response?.json()).toEqual(seedCalendars())
  })

  it('leaves other requests alone', async () => {
    const handle = createCalendarMockHandler()
    expect(
      await handle(new Request('http://api.test/api/v1/recipes'))
    ).toBeUndefined()
  })
})
