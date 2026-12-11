// PROVISIONAL (#83): the calendar endpoint isn't in backend/openapi/peach.yaml
// yet (#82 publishes it). These hand-written types and calls follow the
// contract's conventions from #90 (kebab-case plural paths under /api/v1,
// camelCase JSON, bearer auth, ProblemDetails errors). TODO(#82): once the
// contract is merged, regenerate the client and replace this file's types and
// request functions with the generated ones; the query options below are the
// only thing the UI imports.
//
// The shape assumed here:
//   GET /api/v1/calendars -> GoogleCalendar[]
// It lists the Google calendars the signed-in member can add events to
// (Google's calendarList with accessRole writer or owner), read with the
// member's Google token from Clerk. It answers 403 when the member hasn't
// granted the calendar scopes. The chosen calendar and its colour are stored
// in the household settings as `dinnerCalendar` (see features/settings).
import { queryOptions } from '@tanstack/react-query'
import { client } from '@/api/generated/client.gen'

/**
 * The Google scopes Foodie asks for, on demand in the settings. Foodie only
 * lists calendars and writes events; it never reads events, though Google
 * has no write-only scope for calendars you don't own.
 */
export const CALENDAR_SCOPES = [
  'https://www.googleapis.com/auth/calendar.events',
  'https://www.googleapis.com/auth/calendar.calendarlist.readonly'
] as const

/** A Google calendar the member can add events to. */
export type GoogleCalendar = {
  /** Google's calendar id, e.g. `abc123@group.calendar.google.com`. */
  id: string
  name: string
  /** The member's own main calendar. */
  primary: boolean
  /** The calendar's colour in Google, as `#rrggbb`. */
  backgroundColor: string
}

/**
 * Google's event colours. Events can only use these eleven, by id. The names
 * are the ones Google Calendar shows in Swedish.
 */
export const EVENT_COLORS = [
  {
    id: '1',
    name: 'Lavendel',
    hex: '#7986cb'
  },
  {
    id: '2',
    name: 'Salvia',
    hex: '#33b679'
  },
  {
    id: '3',
    name: 'Druva',
    hex: '#8e24aa'
  },
  {
    id: '4',
    name: 'Flamingo',
    hex: '#e67c73'
  },
  {
    id: '5',
    name: 'Banan',
    hex: '#f6bf26'
  },
  {
    id: '6',
    name: 'Mandarin',
    hex: '#f4511e'
  },
  {
    id: '7',
    name: 'Påfågel',
    hex: '#039be5'
  },
  {
    id: '8',
    name: 'Grafit',
    hex: '#616161'
  },
  {
    id: '9',
    name: 'Blåbär',
    hex: '#3f51b5'
  },
  {
    id: '10',
    name: 'Basilika',
    hex: '#0b8043'
  },
  {
    id: '11',
    name: 'Tomat',
    hex: '#d50000'
  }
] as const

export type EventColorId = (typeof EVENT_COLORS)[number]['id']

/** New dinner calendars get Mandarin. */
export const DEFAULT_EVENT_COLOR: EventColorId = '6'

export function isEventColorId(value: string): value is EventColorId {
  return EVENT_COLORS.some((color) => color.id === value)
}

/**
 * The household's dinner calendar, stored in the settings. `null` there
 * means nothing is synced.
 */
export type DinnerCalendar = {
  calendarId: string
  /** Read-only: the backend fills it in from Google. */
  calendarName: string
  colorId: EventColorId
  /**
   * Read-only: the Clerk user id of the member whose Google account writes
   * the entries. The backend sets it to whoever saves a new `calendarId`.
   */
  connectedByUserId: string
}

const bearer = [
  {
    scheme: 'bearer',
    type: 'http'
  }
] as const

export async function getCalendars(): Promise<GoogleCalendar[]> {
  const { data } = await client.get<
    {
      200: GoogleCalendar[]
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/calendars',
    throwOnError: true
  })
  return data
}

export const calendarsQueryOptions = () =>
  queryOptions({
    queryKey: [
      'calendars'
    ],
    queryFn: getCalendars
  })
