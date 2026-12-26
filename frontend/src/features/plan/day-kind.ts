// What kind of day a planned day is, and what each kind lets the household
// do (#315). The one place that reads a day's dinner and events for it: the
// plan screen, the forms and the mocks all ask here.
import type { PlanDinner, PlanEvent } from '@/api/generated/types.gen'

/**
 * A planned day's kind, decided as the backend decides it: a `noDinner`
 * event first, then a `needLeftovers` event by its source, then the
 * dinner's shape. A `noCooking` event ("Bara värma") decides nothing here: it
 * only limits what the day can make, so such a day is any of the kinds but
 * `noDinner`. See "Day kind" and "Day without cooking" in `CONTEXT.md`.
 */
export type DayKind =
  /** Cooks a recipe of its own. */
  | 'cooking'
  /** No dinner and no deciding event: flagged, emptied by hand, or its recipe deleted. */
  | 'empty'
  /** A `noDinner` event: eating out or away. */
  | 'noDinner'
  /** Eats a cooking day's extra, as the planner (or the household's extra) chose: no deciding event. */
  | 'plannerLeftovers'
  /** Eats ready-made meals the planner chose (#240): no deciding event. */
  | 'plannerFreezer'
  /** A `needLeftovers` event from a day decides it, even with nothing to eat. */
  | 'conditionLeftovers'
  /** A `needLeftovers` event from the freezer decides it. */
  | 'conditionFreezer'

/** What a day of a kind can have done to it, as the contract allows. */
export type DayActions = {
  /** Its dinner can move to another day (`swapPlanDays` `from`). */
  swapFrom: boolean
  /** Another day's dinner can move here (`swapPlanDays` `to`). */
  swapTo: boolean
  /** It can get another recipe that passes its rules (`rerollPlanDay`). */
  reroll: boolean
  /** A recipe can be placed on it (`setPlanDayDinner`). */
  pick: boolean
  /**
   * Its sides can change (`setPlanDaySides`), when it has a dinner. A
   * leftovers day's can also switch between leftovers and made that day (#341).
   */
  side: boolean
  /**
   * Its extra servings can go somewhere else (`setPlanDayExtra`), when the
   * dinner has an extra to place (`PlanDinner.extra` set).
   */
  extra: boolean
}

const NONE: DayActions = {
  swapFrom: false,
  swapTo: false,
  reroll: false,
  pick: false,
  side: false,
  extra: false
}

/** A day the planner filled, or none did: anything can replace it. */
const REPLACEABLE: DayActions = {
  ...NONE,
  swapTo: true,
  reroll: true,
  pick: true
}

/** The planner's leftovers or ready-made meals, with sides of their own. */
const REPLACEABLE_WITH_SIDES: DayActions = {
  ...REPLACEABLE,
  side: true
}

/** A Rester condition decides the main, but not the sides. */
const ONLY_SIDES: DayActions = {
  ...NONE,
  side: true
}

const ACTIONS: Record<DayKind, DayActions> = {
  cooking: {
    swapFrom: true,
    swapTo: true,
    reroll: true,
    pick: true,
    side: true,
    extra: true
  },
  empty: REPLACEABLE,
  plannerLeftovers: REPLACEABLE_WITH_SIDES,
  plannerFreezer: REPLACEABLE_WITH_SIDES,
  // Those change only through their event, except the sides.
  noDinner: NONE,
  conditionLeftovers: ONLY_SIDES,
  conditionFreezer: ONLY_SIDES
}

/**
 * The no-dinner or leftovers event that decides the day, if any: such a day
 * changes only through it. `events` are the day's own. The two never share
 * a day (`noDinner` stands alone).
 */
export function decidingEvent(
  events: readonly PlanEvent[]
): PlanEvent | undefined {
  return (
    events.find((e) => e.kind === 'noDinner') ??
    events.find((e) => e.kind === 'needLeftovers')
  )
}

/**
 * The event that keeps a leftovers event from taking its food from the day,
 * if any: a deciding event, or `noCooking`. `events` are the day's own.
 */
export function notSourceEvent(
  events: readonly PlanEvent[]
): PlanEvent | undefined {
  return decidingEvent(events) ?? events.find((e) => e.kind === 'noCooking')
}

/**
 * The kind of a day with this dinner and these events. `events` are the
 * day's own: callers pick them by date.
 */
export function dayKind(
  dinner: PlanDinner | null | undefined,
  events: readonly PlanEvent[]
): DayKind {
  const decides = decidingEvent(events)
  if (decides?.kind === 'noDinner') return 'noDinner'
  if (decides?.kind === 'needLeftovers') {
    return decides.source.from === 'freezer'
      ? 'conditionFreezer'
      : 'conditionLeftovers'
  }
  if (!dinner) return 'empty'
  if (dinner.leftoversOf) return 'plannerLeftovers'
  if (dinner.fromFreezer.length > 0) return 'plannerFreezer'
  return 'cooking'
}

/**
 * What a day of `kind` can have done to it. Past days and the plan's
 * period are the callers' to check.
 */
export function dayAllows(kind: DayKind): DayActions {
  return ACTIONS[kind]
}
