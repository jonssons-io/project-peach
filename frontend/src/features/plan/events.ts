import { formatDay, weekdayShort } from './dates'
import type { LeftoversSource, PlanEvent, PlanEventKind } from './events-api'

/** "ons 16 dec" */
export function dayName(date: string): string {
  return `${weekdayShort(date).toLowerCase()} ${formatDay(date)}`
}

export const EVENT_KIND_LABELS: Record<PlanEventKind, string> = {
  moreServings: 'Fler portioner',
  limitedTime: 'Tidsgräns',
  needLeftovers: 'Rester',
  special: 'Specialmiddag',
  noDinner: 'Ingen middag'
}

export const EVENT_KIND_DESCRIPTIONS: Record<PlanEventKind, string> = {
  moreServings: 'Middagen lagas till fler, t.ex. när det kommer gäster',
  limitedTime: 'Mer eller mindre tid att laga mat än vanligt',
  needLeftovers:
    'Ni äter rester från en tidigare dag eller matlådor från frysen',
  special: 'Bara recept med en viss specialtagg, t.ex. Fest',
  noDinner: 'Ni äter ute eller är borta, så dagen planeras inte'
}

/** Kinds that can share a day with `kind` (besides more servings). */
const COMBINES: Record<PlanEventKind, readonly PlanEventKind[]> = {
  moreServings: [
    'limitedTime',
    'needLeftovers',
    'special'
  ],
  limitedTime: [
    'moreServings',
    'special'
  ],
  // Nothing is cooked on a leftovers day, so only the servings matter.
  needLeftovers: [
    'moreServings'
  ],
  special: [
    'moreServings',
    'limitedTime'
  ],
  noDinner: []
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
  if (others.includes(kind)) return 'Finns redan den här dagen'
  const blocker = others.find((other) => !canCombine(kind, other))
  return blocker
    ? `Går inte ihop med ${EVENT_KIND_LABELS[blocker].toLowerCase()}`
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
    return 'Portionerna kommer från matlådorna i frysen'
  }
  if (kind === 'noDinner' || kind === 'needLeftovers') {
    const user = events.find(
      (e) =>
        e.id !== exceptId &&
        e.kind === 'needLeftovers' &&
        e.source.from === 'day' &&
        e.source.date === date
    )
    if (user) return `Rester tas härifrån ${dayName(user.date)}`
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
    const there = others.find(
      (e) =>
        e.date === source.date &&
        (e.kind === 'noDinner' || e.kind === 'needLeftovers')
    )
    return there
      ? `${dayName(source.date)} har ${EVENT_KIND_LABELS[there.kind].toLowerCase()}`
      : undefined
  }
  if (others.some((e) => e.date === date && e.kind === 'moreServings')) {
    return 'Går inte ihop med fler portioner: matlådorna bestämmer portionerna'
  }
  const taken = others.find(
    (e) =>
      e.kind === 'needLeftovers' &&
      e.source.from === 'freezer' &&
      e.source.mealIds.some((id) => source.mealIds.includes(id))
  )
  return taken
    ? `En matlåda är redan planerad ${dayName(taken.date)}`
    : undefined
}

/** The event as a short chip text, e.g. "8 port." or "≤ 30 min". */
export function eventSummary(event: PlanEvent): string {
  switch (event.kind) {
    case 'moreServings':
      return `${event.servings} port.`
    case 'limitedTime':
      return `≤ ${event.maxMinutes} min`
    case 'special':
      return event.tag
    case 'needLeftovers':
      return event.source.from === 'freezer'
        ? 'Från frysen'
        : `Från ${weekdayShort(event.source.date).toLowerCase()}`
    default:
      return EVENT_KIND_LABELS[event.kind]
  }
}

/** Kinds in the order chips are shown. */
export function sortEvents(events: PlanEvent[]): PlanEvent[] {
  const order: PlanEventKind[] = [
    'noDinner',
    'needLeftovers',
    'special',
    'moreServings',
    'limitedTime'
  ]
  return [
    ...events
  ].sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind))
}
