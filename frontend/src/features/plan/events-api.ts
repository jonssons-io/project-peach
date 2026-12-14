// Events use the client generated from backend/openapi/peach.yaml (#60's
// contract, PR #198; live in production since 13 December 2026). The query
// options and hooks below are the only thing the UI imports.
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
// PROVISIONAL (#81, carried by #80): a change that touches the active plan
// will answer with `unusedBought`. The contract has none yet (create and
// update answer the event, delete answers 204), so the code below reads it
// only when it's there (see unused-bought.ts). TODO(#80): use the generated
// type once the contract has it.
import {
  queryOptions,
  useMutation,
  useQueryClient
} from '@tanstack/react-query'
import * as sdk from '@/api/generated/sdk.gen'
import type {
  LeftoversSource,
  PlanEvent,
  PlanEventInput
} from '@/api/generated/types.gen'
import { freezerPacksQueryOptions } from '@/features/freezer/api'
import { freezerMealsQueryOptions } from '@/features/freezer/meals-api'
import {
  SHOPPING_QUEUE,
  shoppingListsQueryOptions
} from '@/features/shopping/api'
import { currentPlansQueryOptions } from './api'
import { reportUnusedBought, type WithUnusedBought } from './unused-bought'

export type { LeftoversSource, PlanEvent, PlanEventInput }

export const EVENT_KINDS = [
  'moreServings',
  'limitedTime',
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

export async function createEvent(
  body: PlanEventInput
): Promise<WithUnusedBought<PlanEvent>> {
  const { data } = await sdk.createEvent({
    body,
    throwOnError: true
  })
  return data
}

export async function updateEvent(
  eventId: string,
  body: PlanEventInput
): Promise<WithUnusedBought<PlanEvent>> {
  const { data } = await sdk.updateEvent({
    path: {
      eventId
    },
    body,
    throwOnError: true
  })
  return data
}

export async function deleteEvent(
  eventId: string
): Promise<WithUnusedBought<object> | undefined> {
  const { data } = await sdk.deleteEvent({
    path: {
      eventId
    },
    throwOnError: true
  })
  // A 204 has no body; the client may give an empty object or string.
  return typeof data === 'object' && data !== null ? data : undefined
}

export const eventsQueryOptions = (from: string, to: string) =>
  queryOptions({
    queryKey: [
      'events',
      from,
      to
    ],
    queryFn: () => listEvents(from, to)
  })

/**
 * Events change the plan days they touch, and leftovers reserve freezer
 * meals, so they're fetched again. A changed day in the active plan changes
 * its shopping lists too (#81), and may leave bought ingredients unused.
 */
function useRefresh() {
  const queryClient = useQueryClient()
  return (answer?: WithUnusedBought<object>) => {
    reportUnusedBought(answer)
    return Promise.all([
      queryClient.invalidateQueries({
        queryKey: [
          'events'
        ]
      }),
      queryClient.invalidateQueries({
        queryKey: currentPlansQueryOptions().queryKey
      }),
      queryClient.invalidateQueries({
        queryKey: freezerMealsQueryOptions().queryKey
      }),
      // A day of the active plan holds its packs (#20).
      queryClient.invalidateQueries({
        queryKey: freezerPacksQueryOptions().queryKey
      }),
      queryClient.invalidateQueries({
        queryKey: shoppingListsQueryOptions().queryKey
      })
    ])
  }
}

/** Adds the event, or changes it when `id` is given. */
export function useSaveEvent() {
  const refresh = useRefresh()
  return useMutation({
    mutationFn: ({ id, input }: { id?: string; input: PlanEventInput }) =>
      id ? updateEvent(id, input) : createEvent(input),
    scope: SHOPPING_QUEUE,
    onSuccess: refresh
  })
}

export function useDeleteEvent() {
  const refresh = useRefresh()
  return useMutation({
    mutationFn: (event: PlanEvent) => deleteEvent(event.id),
    scope: SHOPPING_QUEUE,
    onSuccess: refresh
  })
}
