// An in-memory stand-in for the event endpoints (#60, live in production),
// so the plan screen can be tried without the plan calls (#174). It answers
// like the contract: each 409 has its own `code`, checked in the backend's
// order. It is loaded only when VITE_MOCK_API=true (see src/api/mocks.ts).
// Events live for the page's lifetime and reset on reload.
import {
  type PlanEventWithUnusedBought,
  ProblemCode,
  type UnusedBoughtAnswer
} from '@/api/generated/types.gen'
import type { FreezerMeal } from '@/features/freezer/meals-api'
import type { Recipe } from '@/features/recipes/api'
import { sameTag } from '@/features/recipes/protein'
import { daysBetween, isDay, today } from './dates'
import { notSourceEvent } from './day-kind'
import { canCombine } from './events'
import {
  EVENT_KINDS,
  type LeftoversSource,
  MAX_NOTE_LENGTH,
  type PlanEvent,
  type PlanEventInput
} from './events-api'
import { FRIDGE_DAYS } from './leftovers'

function problem(
  status: number,
  title: string,
  detail: string,
  code?: ProblemCode
) {
  return Response.json(
    {
      status,
      title,
      detail,
      ...(code
        ? {
            code
          }
        : {})
    },
    {
      status,
      headers: {
        'Content-Type': 'application/problem+json'
      }
    }
  )
}

const positiveInt = (value: unknown, max: number) =>
  Number.isInteger(value) && (value as number) >= 1 && (value as number) <= max

/** What's wrong with the body, or undefined when it's valid. */
export function invalidEvent(
  body: PlanEventInput,
  todayDay: string,
  recipes: Recipe[],
  meals: FreezerMeal[] = []
): string | undefined {
  if (!isDay(body.date ?? '')) return 'date must be a date as YYYY-MM-DD'
  if (body.date < todayDay) return 'date is before today'
  if (!EVENT_KINDS.includes(body.kind)) return 'kind is not a known kind'
  if (
    body.note != null &&
    (typeof body.note !== 'string' || body.note.trim().length > MAX_NOTE_LENGTH)
  ) {
    return `note must be null or at most ${MAX_NOTE_LENGTH} characters`
  }
  if (body.kind === 'moreServings' && !positiveInt(body.servings, 50)) {
    return 'servings must be a whole number from 1 to 50'
  }
  if (body.kind === 'limitedTime' && !positiveInt(body.maxMinutes, 600)) {
    return 'maxMinutes must be a whole number from 1 to 600'
  }
  if (
    body.kind === 'special' &&
    !recipes.some((recipe) =>
      recipe.specialTags.some((tag) => sameTag(tag, body.tag ?? ''))
    )
  ) {
    return 'tag must be a special tag used on a recipe'
  }
  if (body.kind === 'needLeftovers') {
    const source = body.source
    if (source?.from === 'day') {
      if (!isDay(source.date ?? '')) return 'source.date must be a date'
      if (source.date < todayDay) return 'source.date is before today'
      if (source.date >= body.date) return 'source.date must be before date'
      // Leftovers keep in the fridge for FRIDGE_DAYS (#71).
      if (daysBetween(source.date, body.date) > FRIDGE_DAYS) {
        return `source.date must be at most ${FRIDGE_DAYS} days before date`
      }
    } else if (source?.from === 'freezer') {
      const ids = source.mealIds
      if (!Array.isArray(ids) || ids.length === 0) {
        return 'source.mealIds must name at least one meal'
      }
      if (new Set(ids).size !== ids.length) {
        return 'source.mealIds has a meal twice'
      }
      if (!ids.every((id) => meals.some((meal) => meal.id === id))) {
        return 'source.mealIds has a meal that is not in the freezer'
      }
      // A box a dinner will freeze can only be eaten after that day (#71).
      if (
        meals.some(
          (meal) =>
            ids.includes(meal.id) &&
            meal.plannedFrom !== null &&
            meal.plannedFrom >= body.date
        )
      ) {
        return 'source.mealIds has a meal frozen on or after date'
      }
    } else {
      return "source.from must be 'day' or 'freezer'"
    }
  }
  return undefined
}

/**
 * Why the day can't take `input`, or undefined when it can: the first rule
 * it breaks, in the backend's order. `exceptId` is the event being changed.
 */
export function conflictOf(
  input: PlanEventInput,
  events: PlanEvent[],
  exceptId?: string
):
  | {
      code: ProblemCode
      detail: string
    }
  | undefined {
  const others = events.filter((e) => e.id !== exceptId)
  const onDay = others.filter((e) => e.date === input.date)
  if (onDay.some((e) => e.kind === input.kind)) {
    return {
      code: ProblemCode.EVENT_KIND_TAKEN,
      detail: 'the day already has an event of this kind'
    }
  }
  const freezer = (e: { kind: string; source?: LeftoversSource }) =>
    e.kind === 'needLeftovers' && e.source?.from === 'freezer'
  if (
    onDay.some((e) => !canCombine(input.kind, e.kind)) ||
    (input.kind === 'moreServings' && onDay.some(freezer)) ||
    (freezer(input) && onDay.some((e) => e.kind === 'moreServings'))
  ) {
    return {
      code: ProblemCode.EVENT_KINDS_CLASH,
      detail: 'the day has an event that cannot be combined with this one'
    }
  }
  if (
    (input.kind === 'noDinner' ||
      input.kind === 'needLeftovers' ||
      input.kind === 'noCooking') &&
    others.some(
      (e) =>
        e.kind === 'needLeftovers' &&
        e.source.from === 'day' &&
        e.source.date === input.date
    )
  ) {
    return {
      code: ProblemCode.LEFTOVERS_SOURCE_IN_USE,
      detail: "another day eats this day's leftovers, so it must cook"
    }
  }
  if (input.kind === 'needLeftovers') {
    const { source } = input
    if (
      source.from === 'day' &&
      notSourceEvent(others.filter((e) => e.date === source.date))
    ) {
      return {
        code: ProblemCode.LEFTOVERS_SOURCE_NOT_COOKING,
        detail: "the source day doesn't cook"
      }
    }
    if (
      source.from === 'freezer' &&
      others.some(
        (e) =>
          e.kind === 'needLeftovers' &&
          e.source.from === 'freezer' &&
          e.source.mealIds.some((id) => source.mealIds.includes(id))
      )
    ) {
      return {
        code: ProblemCode.MEAL_RESERVED,
        detail: 'another event has already reserved a meal'
      }
    }
  }
  return undefined
}

type EventMockOptions = {
  recipes: () => Recipe[]
  /** The freezer's ready-made meals, for leftovers from it. */
  meals?: () => FreezerMeal[]
  /**
   * Called with the dates an event change touches and the events as they were
   * before it, so the plan's days can follow (#379).
   */
  onChange?: (dates: string[], before: PlanEvent[]) => void
  /** Events to start with, e.g. in tests. */
  events?: PlanEvent[]
}

/**
 * Answers the event requests from memory. Returns undefined for any other
 * request, so the caller can pass it on.
 */
export function createEventMockHandler({
  recipes,
  meals = () => [],
  onChange = () => {},
  events: initial = []
}: EventMockOptions) {
  const events = [
    ...initial
  ]

  /** The body with only the fields its kind holds. */
  const clean = (body: PlanEventInput): PlanEventInput => {
    const base = {
      date: body.date,
      note: body.note?.trim() || null
    }
    switch (body.kind) {
      case 'moreServings':
        return {
          ...base,
          kind: body.kind,
          servings: body.servings
        }
      case 'limitedTime':
        return {
          ...base,
          kind: body.kind,
          maxMinutes: body.maxMinutes
        }
      case 'special':
        return {
          ...base,
          kind: body.kind,
          tag: body.tag.trim()
        }
      case 'needLeftovers':
        return {
          ...base,
          kind: body.kind,
          source:
            body.source.from === 'day'
              ? {
                  from: 'day',
                  date: body.source.date
                }
              : {
                  from: 'freezer',
                  mealIds: body.source.mealIds
                }
        }
      default:
        return {
          ...base,
          kind: body.kind
        }
    }
  }

  const handle = async (request: Request): Promise<Response | undefined> => {
    const url = new URL(request.url)
    const method = request.method.toUpperCase()

    if (url.pathname === '/api/v1/events') {
      if (method === 'GET') {
        const from = url.searchParams.get('from') ?? ''
        const to = url.searchParams.get('to') ?? ''
        if (!isDay(from) || !isDay(to)) {
          return problem(422, 'Unprocessable Entity', 'from and to are dates')
        }
        return Response.json(
          events
            .filter((e) => e.date >= from && e.date <= to)
            .sort((a, b) => a.date.localeCompare(b.date))
        )
      }
      if (method === 'POST') {
        const body = (await request.json()) as PlanEventInput
        const error = invalidEvent(body, today(), recipes(), meals())
        if (error) return problem(422, 'Unprocessable Entity', error)
        const blocked = conflictOf(body, events)
        if (blocked) {
          return problem(409, 'Conflict', blocked.detail, blocked.code)
        }
        const before = [
          ...events
        ]
        const event = {
          ...clean(body),
          // The contract's ids are UUIDs (#310).
          id: crypto.randomUUID()
        } as PlanEvent
        events.push(event)
        onChange(
          [
            event.date
          ],
          before
        )
        // The mock doesn't work out what a change leaves of the shopping
        // (#80), so `unusedBought` is always null.
        return Response.json(
          {
            ...event,
            unusedBought: null
          } satisfies PlanEventWithUnusedBought,
          {
            status: 201
          }
        )
      }
      return undefined
    }

    const match = url.pathname.match(/^\/api\/v1\/events\/([^/]+)$/)
    if (!match) return undefined
    const index = events.findIndex((e) => e.id === decodeURIComponent(match[1]))
    if (index < 0) {
      return method === 'PUT' || method === 'DELETE'
        ? problem(404, 'Not Found', 'No event with that id.')
        : undefined
    }
    const current = events[index]

    if (method === 'PUT') {
      const body = (await request.json()) as PlanEventInput
      // A past event can't be changed, nor moved into the past.
      const error =
        current.date < today()
          ? 'the event is in the past'
          : invalidEvent(body, today(), recipes(), meals())
      if (error) return problem(422, 'Unprocessable Entity', error)
      const blocked = conflictOf(body, events, current.id)
      if (blocked) {
        return problem(409, 'Conflict', blocked.detail, blocked.code)
      }
      const event = {
        ...clean(body),
        id: current.id
      } as PlanEvent
      const before = [
        ...events
      ]
      events[index] = event
      onChange(
        [
          ...new Set([
            current.date,
            event.date
          ])
        ],
        before
      )
      return Response.json({
        ...event,
        unusedBought: null
      } satisfies PlanEventWithUnusedBought)
    }

    if (method === 'DELETE') {
      if (current.date < today()) {
        return problem(422, 'Unprocessable Entity', 'the event is in the past')
      }
      const before = [
        ...events
      ]
      events.splice(index, 1)
      onChange(
        [
          current.date
        ],
        before
      )
      return Response.json({
        unusedBought: null
      } satisfies UnusedBoughtAnswer)
    }
    return undefined
  }

  return Object.assign(handle, {
    /** The events as they are now, for the plan generator. */
    events: () => events,
    /**
     * Takes planned boxes a plan dropped out of the events that reserved
     * them (#254): an event left with no meal is deleted, so its day is
     * planned as usual again; one with meals left stays with those.
     */
    dropMeals(ids: string[]) {
      const dates: string[] = []
      const before = [
        ...events
      ]
      for (let i = events.length - 1; i >= 0; i--) {
        const event = events[i]
        if (event.kind !== 'needLeftovers' || event.source.from !== 'freezer') {
          continue
        }
        const left = event.source.mealIds.filter((id) => !ids.includes(id))
        if (left.length === event.source.mealIds.length) continue
        dates.push(event.date)
        if (left.length === 0) events.splice(i, 1)
        else
          events[i] = {
            ...event,
            source: {
              from: 'freezer',
              mealIds: left
            }
          }
      }
      if (dates.length > 0) onChange(dates, before)
    },
    /** The day an event reserved the freezer meal for, or null. */
    plannedFor: (mealId: string): string | null =>
      events.find(
        (e) =>
          e.kind === 'needLeftovers' &&
          e.source.from === 'freezer' &&
          e.source.mealIds.includes(mealId)
      )?.date ?? null
  })
}
