// An in-memory stand-in for GET /api/v1/calendars, matching the contract
// (#82): without calendar access it answers 422 with the code
// `calendarAccessMissing`. It is loaded only when VITE_MOCK_API=true (see
// src/api/mocks.ts).
//
// Granting calendar access is faked too (see access.ts): a flag in
// localStorage stands in for the scopes on the member's Google account.
import type { GoogleCalendar } from '@/api/generated/types.gen'

const ACCESS_KEY = 'peach.mock.calendarAccess'

export function mockCalendarAccess(): boolean {
  try {
    return localStorage.getItem(ACCESS_KEY) === 'granted'
  } catch {
    return false
  }
}

export function setMockCalendarAccess(granted: boolean): void {
  if (granted) localStorage.setItem(ACCESS_KEY, 'granted')
  else localStorage.removeItem(ACCESS_KEY)
}

export function seedCalendars(): GoogleCalendar[] {
  return [
    {
      id: 'me@example.com',
      name: 'Min kalender',
      primary: true,
      backgroundColor: '#039be5'
    },
    {
      id: 'familjen@group.calendar.google.com',
      name: 'Familjen',
      primary: false,
      backgroundColor: '#33b679'
    },
    {
      id: 'mat@group.calendar.google.com',
      name: 'Mat',
      primary: false,
      backgroundColor: '#f4511e'
    }
  ]
}

export function createCalendarMockHandler({
  calendars = seedCalendars(),
  hasAccess = mockCalendarAccess
}: {
  calendars?: GoogleCalendar[]
  hasAccess?: () => boolean
} = {}) {
  return async (request: Request): Promise<Response | undefined> => {
    const { pathname } = new URL(request.url)
    if (pathname !== '/api/v1/calendars') return undefined
    if (request.method.toUpperCase() !== 'GET') return undefined

    if (!hasAccess()) {
      return Response.json(
        {
          status: 422,
          title: 'Unprocessable Entity',
          code: 'calendarAccessMissing',
          detail: 'The member has not granted Google Calendar access.'
        },
        {
          status: 422,
          headers: {
            'Content-Type': 'application/problem+json'
          }
        }
      )
    }
    return Response.json(calendars)
  }
}
