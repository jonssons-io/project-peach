// PROVISIONAL (#83): an in-memory stand-in for the calendar endpoint until
// the backend (#82) serves it. TODO(#82): delete with the provisional api.ts.
// It is loaded only when VITE_MOCK_API=true (see src/api/mocks.ts).
//
// Granting calendar access is faked too (see access.ts): a flag in
// localStorage stands in for the scopes on the member's Google account.
import type { GoogleCalendar } from './api'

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
          status: 403,
          title: 'Forbidden',
          detail: 'The member has not granted Google Calendar access.'
        },
        {
          status: 403,
          headers: {
            'Content-Type': 'application/problem+json'
          }
        }
      )
    }
    return Response.json(calendars)
  }
}
