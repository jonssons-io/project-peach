import { t } from '@/lib/i18n'
import { formatWeekdayAndDay, weekdayShortLower } from './dates'
import { notSourceEvent } from './day-kind'
import type { LeftoversSource, PlanEvent, PlanEventKind } from './events-api'

/** "ons 16 dec" */
export function dayName(date: string): string {
  return formatWeekdayAndDay(date)
}

/** "Fler portioner" */
export function eventKindLabel(kind: PlanEventKind): string {
  return t(`plan.events.kindLabel.${kind}`)
}

/** What the kind does, in one line. */
export function eventKindDescription(kind: PlanEventKind): string {
  return t(`plan.events.kindDescription.${kind}`)
}

/** Kinds that can share a day with `kind` (besides more servings). */
const COMBINES: Record<PlanEventKind, readonly PlanEventKind[]> = {
  moreServings: [
    'limitedTime',
    'needLeftovers',
    'special',
    'noCooking'
  ],
  limitedTime: [
    'moreServings',
    'special'
  ],
  // The event decides the main, so only the servings matter, and whether
  // sides can be cooked.
  needLeftovers: [
    'moreServings',
    'noCooking'
  ],
  special: [
    'moreServings',
    'limitedTime'
  ],
  noDinner: [],
  noCooking: [
    'moreServings',
    'needLeftovers'
  ]
}

export function canCombine(a: PlanEventKind, b: PlanEventKind): boolean {
  return a !== b && COMBINES[a].includes(b)
}

/**
 * Why `kind` can't be added to a day that has `others`, or undefined when
 * it can.
 */
export function kindBlockedBy(
  kind: PlanEventKind,
  others: PlanEventKind[]
): string | undefined {
  if (others.includes(kind)) return t('plan.events.blocked.alreadyOnDay')
  const blocker = others.find((other) => !canCombine(kind, other))
  return blocker
    ? t('plan.events.blocked.cannotCombineWith', {
        kind: t(`plan.events.kindInSentence.${blocker}`)
      })
    : undefined
}

/**
 * Why the day can't take an event of `kind`, looking at every event, or
 * undefined when it can. Besides the pairs above, a day whose dinner is
 * another day's leftovers source must cook, and freezer leftovers set the
 * day's servings. `exceptId` is the event being changed.
 */
export function kindBlockedOn(
  kind: PlanEventKind,
  date: string,
  events: PlanEvent[],
  exceptId?: string
): string | undefined {
  const others = events.filter((e) => e.date === date && e.id !== exceptId)
  const blocked = kindBlockedBy(
    kind,
    others.map((e) => e.kind)
  )
  if (blocked) return blocked
  if (
    kind === 'moreServings' &&
    others.some(
      (e) => e.kind === 'needLeftovers' && e.source.from === 'freezer'
    )
  ) {
    return t('plan.events.blocked.servingsFromFreezer')
  }
  if (kind === 'noDinner' || kind === 'needLeftovers' || kind === 'noCooking') {
    const user = events.find(
      (e) =>
        e.id !== exceptId &&
        e.kind === 'needLeftovers' &&
        e.source.from === 'day' &&
        e.source.date === date
    )
    if (user) {
      return t('plan.events.blocked.leftoversTakenFromHere', {
        day: dayName(user.date)
      })
    }
  }
  return undefined
}

/**
 * Why a "need leftovers" event on `date` can't use `source`, or undefined
 * when it can. `exceptId` is the event being changed.
 */
export function sourceBlockedBy(
  source: LeftoversSource,
  date: string,
  events: PlanEvent[],
  exceptId?: string
): string | undefined {
  const others = events.filter((e) => e.id !== exceptId)
  if (source.from === 'day') {
    const there = notSourceEvent(others.filter((e) => e.date === source.date))
    return there
      ? t('plan.events.blocked.sourceDayHas', {
          day: dayName(source.date),
          kind: t(`plan.events.kindInSentence.${there.kind}`)
        })
      : undefined
  }
  if (others.some((e) => e.date === date && e.kind === 'moreServings')) {
    return t('plan.events.blocked.freezerWithMoreServings')
  }
  const taken = others.find(
    (e) =>
      e.kind === 'needLeftovers' &&
      e.source.from === 'freezer' &&
      e.source.mealIds.some((id) => source.mealIds.includes(id))
  )
  return taken
    ? t('plan.events.blocked.mealAlreadyPlanned', {
        day: dayName(taken.date)
      })
    : undefined
}

/** The event with its kind, e.g. "Tidsgräns: ≤ 30 min" or "Bara värma". */
export function eventTitle(event: PlanEvent): string {
  const kind = eventKindLabel(event.kind)
  const summary = eventSummary(event)
  return summary === kind
    ? kind
    : t('planWeeks.condition.kindWithSummary', {
        kind,
        summary
      })
}

/** The event as a short chip text, e.g. "8 port." or "≤ 30 min". */
export function eventSummary(event: PlanEvent): string {
  switch (event.kind) {
    case 'moreServings':
      return t('plan.events.summary.servings', {
        servings: event.servings
      })
    case 'limitedTime':
      return t('plan.events.summary.maxMinutes', {
        minutes: event.maxMinutes
      })
    case 'special':
      return event.tag
    case 'needLeftovers':
      return event.source.from === 'freezer'
        ? t('plan.events.summary.fromFreezer')
        : t('plan.events.summary.fromDay', {
            weekday: weekdayShortLower(event.source.date)
          })
    default:
      return eventKindLabel(event.kind)
  }
}

/** Kinds in the order chips are shown. */
export function sortEvents(events: PlanEvent[]): PlanEvent[] {
  const order: PlanEventKind[] = [
    'noDinner',
    'needLeftovers',
    'special',
    'noCooking',
    'moreServings',
    'limitedTime'
  ]
  return [
    ...events
  ].sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind))
}
