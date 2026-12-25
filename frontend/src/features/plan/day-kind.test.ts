import { describe, expect, it } from 'vitest'
import type { PlanDinner, PlanEvent } from '@/api/generated/types.gen'
import {
  type DayActions,
  type DayKind,
  dayAllows,
  dayKind,
  decidingEvent
} from './day-kind'

const DATE = '2026-12-22'

const cooked: PlanDinner = {
  recipeId: 'rec-1',
  recipeName: 'Köttfärssås',
  servings: 4,
  leftoversOf: null,
  fromFreezer: [],
  packs: [],
  side: null,
  sides: [],
  extra: null
}
const leftovers: PlanDinner = {
  ...cooked,
  servings: 2,
  leftoversOf: '2026-12-21'
}
const freezer: PlanDinner = {
  ...cooked,
  fromFreezer: [
    {
      mealId: 'meal-1',
      recipeId: 'rec-1',
      recipeName: 'Köttfärssås',
      servings: 4
    }
  ]
}

const noDinner: PlanEvent = {
  id: 'e-none',
  date: DATE,
  kind: 'noDinner',
  note: null
}
const fromDay: PlanEvent = {
  id: 'e-day',
  date: DATE,
  kind: 'needLeftovers',
  note: null,
  source: {
    from: 'day',
    date: '2026-12-21'
  }
}
const fromFreezer: PlanEvent = {
  id: 'e-freezer',
  date: DATE,
  kind: 'needLeftovers',
  note: null,
  source: {
    from: 'freezer',
    mealIds: [
      'meal-1'
    ]
  }
}
const moreServings: PlanEvent = {
  id: 'e-more',
  date: DATE,
  kind: 'moreServings',
  note: null,
  servings: 6
}

const ALL: DayActions = {
  swapFrom: true,
  swapTo: true,
  reroll: true,
  pick: true,
  side: true,
  extra: true
}
const REPLACEABLE: DayActions = {
  swapFrom: false,
  swapTo: true,
  reroll: true,
  pick: true,
  side: false,
  extra: false
}
/** The planner's leftovers or ready-made meals: their sides can change (#341). */
const WITH_SIDES: DayActions = {
  ...REPLACEABLE,
  side: true
}
const NONE: DayActions = {
  swapFrom: false,
  swapTo: false,
  reroll: false,
  pick: false,
  side: false,
  extra: false
}
/** A Rester condition decides the main, but not the sides (#341). */
const ONLY_SIDES: DayActions = {
  ...NONE,
  side: true
}

// Every kind, from the dinner and events the contract gives a day of it
// (`PlanDinner`, `PlanDay.dinner`), and what the contract lets it do.
const cases: [
  string,
  PlanDinner | null,
  PlanEvent[],
  DayKind,
  DayActions
][] = [
  [
    'a recipe of its own',
    cooked,
    [],
    'cooking',
    ALL
  ],
  [
    'a recipe and a moreServings event',
    cooked,
    [
      moreServings
    ],
    'cooking',
    ALL
  ],
  [
    'no dinner and no event',
    null,
    [],
    'empty',
    REPLACEABLE
  ],
  [
    'no dinner and an event that decides nothing',
    null,
    [
      moreServings
    ],
    'empty',
    REPLACEABLE
  ],
  [
    'the planner’s leftovers',
    leftovers,
    [],
    'plannerLeftovers',
    WITH_SIDES
  ],
  [
    'the planner’s ready-made meals',
    freezer,
    [],
    'plannerFreezer',
    WITH_SIDES
  ],
  [
    'a noDinner event',
    null,
    [
      noDinner
    ],
    'noDinner',
    NONE
  ],
  // Not a day the contract gives: the event still decides it.
  [
    'a noDinner event and a stale dinner',
    leftovers,
    [
      noDinner
    ],
    'noDinner',
    NONE
  ],
  [
    'leftovers from a day',
    leftovers,
    [
      fromDay
    ],
    'conditionLeftovers',
    ONLY_SIDES
  ],
  [
    'leftovers from a day with nothing to eat',
    null,
    [
      fromDay
    ],
    'conditionLeftovers',
    ONLY_SIDES
  ],
  [
    'leftovers from the freezer',
    freezer,
    [
      fromFreezer
    ],
    'conditionFreezer',
    ONLY_SIDES
  ],
  [
    'leftovers from the freezer with its meals gone',
    null,
    [
      fromFreezer
    ],
    'conditionFreezer',
    ONLY_SIDES
  ]
]

describe('dayKind and dayAllows', () => {
  it.each(cases)('a day with %s', (_, dinner, events, kind, actions) => {
    expect(dayKind(dinner, events)).toBe(kind)
    expect(dayAllows(kind)).toEqual(actions)
    expect(decidingEvent(events)?.kind).toBe(
      kind === 'noDinner'
        ? 'noDinner'
        : kind === 'conditionLeftovers' || kind === 'conditionFreezer'
          ? 'needLeftovers'
          : undefined
    )
  })
})
