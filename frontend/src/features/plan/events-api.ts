// PROVISIONAL (#61): the event endpoints aren't in backend/openapi/peach.yaml
// yet (#60 publishes them). These hand-written types and calls follow the
// contract's conventions from #90 (kebab-case plural paths under /api/v1,
// camelCase JSON, bearer auth, ProblemDetails errors), and the assumed
// contract is posted on #60. TODO(#60): once the contract is merged,
// regenerate the client and replace this file's types and request functions
// with the generated ones; the query options and hooks below are the only
// thing the UI imports.
//
// The shape assumed here:
//   GET    /api/v1/events?from=YYYY-MM-DD&to=YYYY-MM-DD -> PlanEvent[]
//   POST   /api/v1/events               PlanEventInput -> 201 PlanEvent
//   PUT    /api/v1/events/{eventId}     PlanEventInput -> PlanEvent
//   DELETE /api/v1/events/{eventId}     -> 204
// An event belongs to the household and a date, not to a plan. A day has at
// most one event of each kind; "no dinner" stands alone, and "need leftovers"
// can only be combined with "more servings" (409 otherwise). 422 for a past
// date or invalid values. Every change re-proposes the plan days it touches,
// in the draft and in the active plan.
//
// "Need leftovers" names its source: an earlier day, from today on, that is
// cooked bigger (that day can't have "no dinner" or "need leftovers" itself,
// 409), or one or more ready-made meals from the freezer (#57). Freezer
// meals are reserved by the event, so no other event can take them (409),
// and their servings are the day's, so that source can't be combined with
// "more servings" (409). The reservation shows as `plannedFor` on the meal.
//
// PROVISIONAL (#81): a change that touches the active plan answers with
// `unusedBought` as well (see unused-bought.ts), so DELETE answers 200 with
// `{ unusedBought }`. A 204 still works, as no warning.
import {
  queryOptions,
  useMutation,
  useQueryClient
} from '@tanstack/react-query'
import { client } from '@/api/generated/client.gen'
import { freezerMealsQueryOptions } from '@/features/freezer/meals-api'
import {
  SHOPPING_QUEUE,
  shoppingListsQueryOptions
} from '@/features/shopping/api'
import { currentPlansQueryOptions } from './api'
import { reportUnusedBought, type WithUnusedBought } from './unused-bought'

export const EVENT_KINDS = [
  'moreServings',
  'limitedTime',
  'needLeftovers',
  'special',
  'noDinner'
] as const

export type PlanEventKind = (typeof EVENT_KINDS)[number]

/** Where a "need leftovers" day's dinner comes from. */
export type LeftoversSource =
  | {
      /**
       * An earlier day, from today on, whose dinner is cooked bigger by
       * this day's servings.
       */
      from: 'day'
      /** YYYY-MM-DD */
      date: string
    }
  | {
      /**
       * Ready-made meals in the freezer, reserved by this event. The day's
       * servings are theirs together.
       */
      from: 'freezer'
      /** At least one. */
      mealIds: string[]
    }

/** What a kind of event holds, besides the date and the note. */
export type PlanEventDetails =
  | {
      /** The dinner is cooked for this many servings in all. */
      kind: 'moreServings'
      servings: number
    }
  | {
      /** The day's longest cooking time. */
      kind: 'limitedTime'
      maxMinutes: number
    }
  | {
      /** Nothing is cooked: the day eats leftovers from `source`. */
      kind: 'needLeftovers'
      source: LeftoversSource
    }
  | {
      /** Only recipes with this special tag can fill the day. */
      kind: 'special'
      tag: string
    }
  | {
      /** Eating out or away: the day gets no dinner. */
      kind: 'noDinner'
    }

export type PlanEventInput = PlanEventDetails & {
  /** YYYY-MM-DD */
  date: string
  /** A short note, e.g. "Mormor kommer"; at most 60 characters. */
  note: string | null
}

export type PlanEvent = PlanEventInput & {
  id: string
}

export const MAX_NOTE_LENGTH = 60

const bearer = [
  {
    scheme: 'bearer',
    type: 'http'
  }
] as const

const jsonHeaders = {
  'Content-Type': 'application/json'
}

export async function listEvents(from: string, to: string) {
  const { data } = await client.get<
    {
      200: PlanEvent[]
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/events',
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
  const { data } = await client.post<
    {
      201: WithUnusedBought<PlanEvent>
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/events',
    body,
    headers: jsonHeaders,
    throwOnError: true
  })
  return data
}

export async function updateEvent(
  eventId: string,
  body: PlanEventInput
): Promise<WithUnusedBought<PlanEvent>> {
  const { data } = await client.put<
    {
      200: WithUnusedBought<PlanEvent>
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/events/{eventId}',
    path: {
      eventId
    },
    body,
    headers: jsonHeaders,
    throwOnError: true
  })
  return data
}

export async function deleteEvent(
  eventId: string
): Promise<WithUnusedBought<object> | undefined> {
  const { data } = await client.delete<
    {
      200: WithUnusedBought<object>
      204: undefined
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/events/{eventId}',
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
