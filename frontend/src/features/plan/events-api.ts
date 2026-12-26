// Events use the client generated from backend/openapi/peach.yaml (#60's
// contract, PR #198; live in production since 13 December 2026). Adding,
// changing and removing one are plan edits (edits.ts).
//
// An event belongs to the household and a date, not to a plan. A day has at
// most one event of each kind; "no dinner" stands alone, and "need
// leftovers" can only be combined with "more servings". Each 409 carries its
// own `code` (see `problemCode()` in `@/api/problem`), checked in this order:
// eventKindTaken, eventKindsClash, leftoversSourceInUse,
// leftoversSourceNotCooking, mealReserved. 422 for a past date or invalid
// values. Every change re-proposes the plan days it touches, in the draft
// and in the active plan.
//
// Every change answers with `unusedBought` (#80), null when it leaves nothing
// bought over (see unused-bought.ts). Delete answers 200 with only that.
import { queryOptions } from '@tanstack/react-query'
import * as sdk from '@/api/generated/sdk.gen'
import type {
  LeftoversSource,
  PlanEvent,
  PlanEventInput
} from '@/api/generated/types.gen'
import { cachedKeys } from '@/api/stale'

export type { LeftoversSource, PlanEvent, PlanEventInput }

export const EVENT_KINDS = [
  'moreServings',
  'limitedTime',
  'noCooking',
  'needLeftovers',
  'special',
  'noDinner'
] as const

export type PlanEventKind = PlanEventInput['kind']

/** What a kind of event holds, besides the date and the note. */
export type PlanEventDetails = PlanEventInput extends infer E
  ? E extends PlanEventInput
    ? Omit<E, 'date' | 'note'>
    : never
  : never

export const MAX_NOTE_LENGTH = 60

export async function listEvents(from: string, to: string) {
  const { data } = await sdk.listEvents({
    query: {
      from,
      to
    },
    throwOnError: true
  })
  return data
}

export const eventsQueryOptions = (from: string, to: string) =>
  queryOptions({
    queryKey: [
      ...cachedKeys.events,
      from,
      to
    ],
    queryFn: () => listEvents(from, to)
  })
