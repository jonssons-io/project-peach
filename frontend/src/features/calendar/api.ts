// Google Calendar uses the client generated from backend/openapi/peach.yaml
// (#82's contract, PR #199). The chosen calendar and its colour are stored in
// the household settings as `dinnerCalendar`.
//
// `GET /api/v1/calendars` lists the Google calendars the signed-in member can
// add events to, read with the member's Google token from Clerk. Missing
// access is a 422 with the code `calendarAccessMissing` (connect Google
// Calendar again) or, when saving, `calendarNotWritable` (pick another
// calendar); read the code with `problemCode()`. A Google or Clerk outage is
// a 500.
import { queryOptions } from '@tanstack/react-query'
import type { ParseKeys } from 'i18next'
import { listCalendars } from '@/api/generated/sdk.gen'
import type {
  DinnerCalendarProblem,
  EventColorId,
  GoogleCalendar
} from '@/api/generated/types.gen'
import { problemCode } from '@/api/problem'
import { t } from '@/lib/i18n'

export type {
  DinnerCalendar,
  DinnerCalendarProblem,
  EventColorId,
  GoogleCalendar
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

export async function getCalendars(): Promise<GoogleCalendar[]> {
  const { data } = await listCalendars({
    throwOnError: true
  })
  return data
}

/**
 * The member's Google account isn't connected to Clerk or hasn't granted the
 * calendar scopes (422 `calendarAccessMissing`): ask them to connect again.
 */
export const isCalendarAccessMissing = (error: unknown) =>
  problemCode(error) === 'calendarAccessMissing'

/**
 * The member can't add events to the chosen calendar (422
 * `calendarNotWritable`): ask them to pick another one.
 */
export const isCalendarNotWritable = (error: unknown) =>
  problemCode(error) === 'calendarNotWritable'

/**
 * What a saved calendar's `problem` asks of the member. `calendarUnavailable`
 * is fixed by picking a calendar; `reconnect` and any value this build
 * doesn't know are fixed by connecting Google again and saving the calendar.
 * Both are cleared by saving (the backend checks the calendar again).
 */
export function calendarProblemAction(
  problem: DinnerCalendarProblem | null | undefined
): 'none' | 'reconnect' | 'pickCalendar' {
  if (!problem) return 'none'
  return problem === 'calendarUnavailable' ? 'pickCalendar' : 'reconnect'
}

export const calendarsQueryOptions = () =>
  queryOptions({
    queryKey: [
      'calendars'
    ],
    queryFn: getCalendars,
    // A 422 won't change by asking again; the member has to reconnect first.
    retry: (failureCount, error) =>
      !isCalendarAccessMissing(error) && failureCount < 3
  })
