// PROVISIONAL (#83): the calendar endpoint isn't in backend/openapi/peach.yaml
// yet (#82 publishes it). These hand-written types and calls follow the
// contract's conventions from #90 (kebab-case plural paths under /api/v1,
// camelCase JSON, bearer auth, ProblemDetails errors). TODO(#82): once the
// contract is merged, regenerate the client and replace `GoogleCalendar` and
// `getCalendars` with the generated ones; the query options below are the
// only thing the UI imports.
//
// The shape assumed here:
//   GET /api/v1/calendars -> GoogleCalendar[]
// It lists the Google calendars the signed-in member can add events to
// (Google's calendarList with accessRole writer or owner), read with the
// member's Google token from Clerk. It answers 403 when the member hasn't
// granted the calendar scopes. The chosen calendar and its colour are stored
// in the household settings as `dinnerCalendar`, whose types do come from the
// contract (#42).
import { queryOptions } from '@tanstack/react-query'
import type { ParseKeys } from 'i18next'
import { client } from '@/api/generated/client.gen'
import type { EventColorId } from '@/api/generated/types.gen'
import { t } from '@/lib/i18n'

export type {
  DinnerCalendar,
  EventColorId
} from '@/api/generated/types.gen'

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
 * (`eventColorName`) are the ones Google Calendar shows.
 */
export const EVENT_COLORS = [
  {
    id: '1',
    nameKey: 'calendar.eventColors.lavender',
    hex: '#7986cb'
  },
  {
    id: '2',
    nameKey: 'calendar.eventColors.sage',
    hex: '#33b679'
  },
  {
    id: '3',
    nameKey: 'calendar.eventColors.grape',
    hex: '#8e24aa'
  },
  {
    id: '4',
    nameKey: 'calendar.eventColors.flamingo',
    hex: '#e67c73'
  },
  {
    id: '5',
    nameKey: 'calendar.eventColors.banana',
    hex: '#f6bf26'
  },
  {
    id: '6',
    nameKey: 'calendar.eventColors.tangerine',
    hex: '#f4511e'
  },
  {
    id: '7',
    nameKey: 'calendar.eventColors.peacock',
    hex: '#039be5'
  },
  {
    id: '8',
    nameKey: 'calendar.eventColors.graphite',
    hex: '#616161'
  },
  {
    id: '9',
    nameKey: 'calendar.eventColors.blueberry',
    hex: '#3f51b5'
  },
  {
    id: '10',
    nameKey: 'calendar.eventColors.basil',
    hex: '#0b8043'
  },
  {
    id: '11',
    nameKey: 'calendar.eventColors.tomato',
    hex: '#d50000'
  }
] as const satisfies readonly {
  id: EventColorId
  nameKey: ParseKeys
  hex: string
}[]

/** A colour's name, as Google Calendar shows it. */
export function eventColorName(id: EventColorId): string {
  const color = EVENT_COLORS.find((c) => c.id === id)
  return color ? t(color.nameKey) : id
}

/** New dinner calendars get Mandarin. */
export const DEFAULT_EVENT_COLOR: EventColorId = '6'

export function isEventColorId(value: string): value is EventColorId {
  return EVENT_COLORS.some((color) => color.id === value)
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
