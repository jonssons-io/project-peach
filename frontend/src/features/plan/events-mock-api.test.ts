import { describe, expect, it } from 'vitest'
import {
  ING_BROCCOLI,
  REC_FLASKFILE,
  REC_KOTTFARSSAS,
  REC_ROSTAD_BROCCOLI,
  REC_WRAPS
} from '@/api/mock-ids'
import { seedRecipes } from '@/features/recipes/mock-api'
import { planSide } from '@/features/recipes/sides'
import { DEFAULT_SETTINGS } from '@/features/settings/settings'
import { tk } from '@/test/tk'
import { addDays, today } from './dates'
import {
  canCombine,
  dayName,
  kindBlockedBy,
  kindBlockedOn,
  sourceBlockedBy
} from './events'
import type { PlanEvent, PlanEventDetails, PlanEventInput } from './events-api'
import {
  conflictOf,
  createEventMockHandler,
  invalidEvent
} from './events-mock-api'
import { createPlanMockHandler, generateDays } from './mock-api'

const settings = {
  ...DEFAULT_SETTINGS,
  recipeGapDays: 0,
  defaultServings: 4
}

const period = {
  firstDay: '2026-12-14',
  lastDay: '2026-12-17'
}

function event(date: string, details: PlanEventDetails): PlanEvent {
  return {
    id: `e-${date}-${details.kind}`,
    date,
    note: null,
    ...details
  } as PlanEvent
}

const meals = [
  {
    id: 'm1',
    recipeId: REC_KOTTFARSSAS,
    servings: 2,
    addedOn: '2026-11-01',
    plannedFor: null,
    plannedFrom: null
  },
  {
    id: 'm2',
    recipeId: REC_KOTTFARSSAS,
    servings: 3,
    addedOn: '2026-11-02',
    plannedFor: null,
    plannedFrom: null
  }
]

// `withMeals` false: no boxes in the freezer, so the planner's ready-made
// fallback (#240) doesn't fill the days these tests leave empty.
function generate(events: PlanEvent[], withMeals = true) {
  return generateDays(period, {
    recipes: seedRecipes(),
    settings,
    earlier: [],
    events,
    meals: withMeals ? meals : [],
    random: () => 0
  })
}

const fromDay = (date: string) =>
  ({
    kind: 'needLeftovers',
    source: {
      from: 'day',
      date
    }
  }) as const

const fromFreezer = (...mealIds: string[]) =>
  ({
    kind: 'needLeftovers',
    source: {
      from: 'freezer',
      mealIds
    }
  }) as const

describe('event combinations', () => {
  it('allows one of each kind, with no dinner alone', () => {
    expect(canCombine('moreServings', 'limitedTime')).toBe(true)
    expect(canCombine('needLeftovers', 'moreServings')).toBe(true)
    expect(canCombine('needLeftovers', 'special')).toBe(false)
    expect(canCombine('noDinner', 'moreServings')).toBe(false)
    expect(
      kindBlockedBy('special', [
        'special'
      ])
    ).toBe(tk('plan.events.blocked.alreadyOnDay'))
    expect(
      kindBlockedBy('limitedTime', [
        'noDinner'
      ])
    ).toBe(
      tk('plan.events.blocked.cannotCombineWith', {
        kind: tk('plan.events.kindInSentence.noDinner')
      })
    )
    expect(
      kindBlockedBy('special', [
        'moreServings'
      ])
    ).toBeUndefined()
  })
})

describe('generateDays with events', () => {
  it('never plans a special-tagged recipe on an ordinary day', () => {
    const days = generateDays(
      {
        firstDay: '2026-12-14',
        lastDay: '2027-01-10'
      },
      {
        recipes: seedRecipes(),
        settings,
        earlier: [],
        random: Math.random
      }
    )
    expect(days.some((d) => d.dinner?.recipeId === REC_WRAPS)).toBe(false)
  })

  it('fills a special day only with recipes that have its tag', () => {
    const days = generate(
      [
        event('2026-12-15', {
          kind: 'special',
          tag: 'fest'
        }),
        event('2026-12-16', {
          kind: 'special',
          tag: 'Kräftskiva'
        })
      ],
      false
    )
    expect(days[1].dinner?.recipeId).toBe(REC_WRAPS)
    expect(days[2].dinner).toBeNull()
  })

  it('keeps to the time limit and scales the servings', () => {
    const days = generate(
      [
        event('2026-12-14', {
          kind: 'limitedTime',
          maxMinutes: 40
        }),
        event('2026-12-14', {
          kind: 'moreServings',
          servings: 8
        }),
        event('2026-12-15', {
          kind: 'limitedTime',
          maxMinutes: 10
        })
      ],
      false
    )
    expect(days[0].dinner).toEqual({
      recipeId: REC_FLASKFILE,
      recipeName: 'Fläskfilé med gräddsås',
      servings: 8,
      leftoversOf: null,
      fromFreezer: [],
      packs: [],
      sides: [
        {
          kind: 'recipe',
          recipeId: REC_ROSTAD_BROCCOLI,
          always: true,
          servings: 8,
          leftovers: false,
          needsCooking: true,
          canBeLeftovers: false
        }
      ],
      // Leftover friendly, with "always make leftovers" off (#71).
      extra: {
        use: 'none',
        servings: 0,
        date: null
      }
    })
    expect(days[1].dinner).toBeNull()
  })

  it('skips a no-dinner day', () => {
    const days = generate([
      event('2026-12-15', {
        kind: 'noDinner'
      })
    ])
    expect(days[1].dinner).toBeNull()
    expect(days[2].dinner).not.toBeNull()
  })

  it('eats an earlier day’s dinner on a leftovers day, cooked bigger', () => {
    const days = generate([
      event('2026-12-15', fromDay('2026-12-14')),
      event('2026-12-16', fromDay('2026-12-14')),
      event('2026-12-16', {
        kind: 'moreServings',
        servings: 2
      })
    ])
    const cooked = days[0].dinner
    expect(cooked?.servings).toBe(4 + 4 + 2)
    const main = seedRecipes().find((r) => r.id === cooked?.recipeId)
    if (!main) throw new Error('no recipe')
    const servedAt = (servings: number) =>
      main.sides.map((side) =>
        planSide(side, main, servings, side.kind === 'recipe')
      )
    expect(days[1].dinner).toEqual({
      recipeId: cooked?.recipeId,
      recipeName: cooked?.recipeName,
      servings: 4,
      leftoversOf: '2026-12-14',
      fromFreezer: [],
      packs: [],
      // The cooking day's sides (#73), in the day's own amounts.
      sides: servedAt(4),
      extra: null
    })
    expect(days[2].dinner).toEqual({
      recipeId: cooked?.recipeId,
      recipeName: cooked?.recipeName,
      servings: 2,
      leftoversOf: '2026-12-14',
      fromFreezer: [],
      packs: [],
      // The cooking day's sides (#73), in the day's own amounts.
      sides: servedAt(2),
      extra: null
    })
  })

  it('has no leftovers from outside the plan or a day without dinner', () => {
    const days = generate([
      event('2026-12-14', fromDay('2026-12-13')),
      event('2026-12-16', {
        kind: 'noDinner'
      }),
      event('2026-12-17', fromDay('2026-12-16'))
    ])
    expect(days[0].dinner).toBeNull()
    expect(days[3].dinner).toBeNull()
  })

  it('eats boxes from the freezer, skipping ones no longer there', () => {
    const days = generate([
      event('2026-12-15', {
        kind: 'needLeftovers',
        source: {
          from: 'freezer',
          mealIds: [
            'm1',
            'm2',
            'gone'
          ]
        }
      })
    ])
    expect(days[1].dinner).toEqual({
      recipeId: REC_KOTTFARSSAS,
      recipeName: 'Köttfärssås',
      servings: 5,
      leftoversOf: null,
      fromFreezer: [
        {
          mealId: 'm1',
          recipeId: REC_KOTTFARSSAS,
          recipeName: 'Köttfärssås',
          servings: 2
        },
        {
          mealId: 'm2',
          recipeId: REC_KOTTFARSSAS,
          recipeName: 'Köttfärssås',
          servings: 3
        }
      ],
      packs: [],
      // The day makes the first meal's recipe's side (#341).
      sides: [
        {
          kind: 'ingredient',
          ingredientId: ING_BROCCOLI,
          always: true,
          amount: 500,
          leftovers: false,
          needsCooking: false,
          canBeLeftovers: false
        }
      ],
      extra: null
    })
    expect(days[0].dinner?.servings).toBe(4)
  })

  it('keeps the days it is told to keep', () => {
    const days = generateDays(period, {
      recipes: seedRecipes(),
      settings,
      earlier: [],
      keep: new Map([
        [
          '2026-12-14',
          REC_KOTTFARSSAS
        ],
        [
          '2026-12-15',
          null
        ]
      ]),
      random: () => 0
    })
    expect(days[0].dinner?.recipeId).toBe(REC_KOTTFARSSAS)
    expect(days[1].dinner).toBeNull()
  })
})

describe('invalidEvent', () => {
  const t = '2026-12-08'
  it('checks the date, values and tag', () => {
    const recipes = seedRecipes()
    expect(
      invalidEvent(
        {
          date: t,
          kind: 'noDinner',
          note: 'Bio'
        },
        t,
        recipes
      )
    ).toBeUndefined()
    expect(
      invalidEvent(
        {
          date: addDays(t, -1),
          kind: 'noDinner',
          note: null
        },
        t,
        recipes
      )
    ).toMatch('before today')
    expect(
      invalidEvent(
        {
          date: t,
          kind: 'moreServings',
          servings: 0,
          note: null
        },
        t,
        recipes
      )
    ).toMatch('servings')
    expect(
      invalidEvent(
        {
          date: t,
          kind: 'special',
          tag: 'Kräftskiva',
          note: null
        },
        t,
        recipes
      )
    ).toMatch('tag')
  })

  it('checks where leftovers come from', () => {
    const recipes = seedRecipes()
    const leftovers = (source: unknown) =>
      invalidEvent(
        {
          date: addDays(t, 2),
          kind: 'needLeftovers',
          source,
          note: null
        } as PlanEvent,
        t,
        recipes,
        meals
      )
    expect(
      leftovers({
        from: 'day',
        date: t
      })
    ).toBeUndefined()
    expect(
      leftovers({
        from: 'day',
        date: addDays(t, -1)
      })
    ).toMatch('before today')
    expect(
      leftovers({
        from: 'day',
        date: addDays(t, 2)
      })
    ).toMatch('before date')
    expect(
      leftovers({
        from: 'freezer',
        mealIds: [
          'm1'
        ]
      })
    ).toBeUndefined()
    expect(
      leftovers({
        from: 'freezer',
        mealIds: []
      })
    ).toMatch('at least one')
    expect(
      leftovers({
        from: 'freezer',
        mealIds: [
          'x'
        ]
      })
    ).toMatch('not in the freezer')
    // Leftovers keep for two days in the fridge (#71).
    expect(
      invalidEvent(
        {
          date: addDays(t, 3),
          kind: 'needLeftovers',
          source: {
            from: 'day',
            date: t
          },
          note: null
        } as PlanEvent,
        t,
        recipes,
        meals
      )
    ).toMatch('at most 2 days')
  })

  it('takes a box a dinner will freeze only after that day (#71)', () => {
    const planned = [
      {
        id: 'p1',
        recipeId: REC_KOTTFARSSAS,
        servings: 4,
        addedOn: addDays(t, 1),
        plannedFor: null,
        plannedFrom: addDays(t, 1)
      }
    ]
    const on = (date: string) =>
      invalidEvent(
        {
          date,
          kind: 'needLeftovers',
          source: {
            from: 'freezer',
            mealIds: [
              'p1'
            ]
          },
          note: null
        } as PlanEvent,
        t,
        seedRecipes(),
        planned
      )
    expect(on(addDays(t, 1))).toMatch('frozen on or after')
    expect(on(addDays(t, 2))).toBeUndefined()
  })
})

describe('leftovers rules', () => {
  const events = [
    event('2026-12-16', fromDay('2026-12-14')),
    event('2026-12-17', {
      kind: 'needLeftovers',
      source: {
        from: 'freezer',
        mealIds: [
          'm1'
        ]
      }
    })
  ]
  it('keeps a source day cooking', () => {
    expect(kindBlockedOn('noDinner', '2026-12-14', events)).toBe(
      tk('plan.events.blocked.leftoversTakenFromHere', {
        day: dayName('2026-12-16')
      })
    )
    expect(kindBlockedOn('limitedTime', '2026-12-14', events)).toBeUndefined()
  })
  it('lets freezer boxes set the servings', () => {
    expect(kindBlockedOn('moreServings', '2026-12-17', events)).toBe(
      tk('plan.events.blocked.servingsFromFreezer')
    )
    expect(kindBlockedOn('moreServings', '2026-12-16', events)).toBeUndefined()
  })
  it('refuses a source without dinner, or a box already planned', () => {
    expect(
      sourceBlockedBy(
        {
          from: 'day',
          date: '2026-12-16'
        },
        '2026-12-17',
        events
      )
    ).toBe(
      tk('plan.events.blocked.sourceDayHas', {
        day: dayName('2026-12-16'),
        kind: tk('plan.events.kindInSentence.needLeftovers')
      })
    )
    expect(
      sourceBlockedBy(
        {
          from: 'freezer',
          mealIds: [
            'm1'
          ]
        },
        '2026-12-15',
        events
      )
    ).toBe(
      tk('plan.events.blocked.mealAlreadyPlanned', {
        day: dayName('2026-12-17')
      })
    )
    expect(
      sourceBlockedBy(
        {
          from: 'freezer',
          mealIds: [
            'm1'
          ]
        },
        '2026-12-17',
        events,
        events[1].id
      )
    ).toBeUndefined()
  })
})

describe('conflictOf (#207)', () => {
  const on = (date: string, details: PlanEventDetails) => event(date, details)
  const input = (date: string, details: PlanEventDetails) =>
    ({
      date,
      note: null,
      ...details
    }) as PlanEventInput

  it('gives each 409 its own code', () => {
    const rule = (i: PlanEventInput, events: PlanEvent[]) =>
      conflictOf(i, events)?.code
    expect(
      rule(
        input('2026-12-15', {
          kind: 'noDinner'
        }),
        [
          on('2026-12-15', {
            kind: 'noDinner'
          })
        ]
      )
    ).toBe('eventKindTaken')
    expect(
      rule(
        input('2026-12-15', {
          kind: 'limitedTime',
          maxMinutes: 20
        }),
        [
          on('2026-12-15', {
            kind: 'noDinner'
          })
        ]
      )
    ).toBe('eventKindsClash')
    expect(
      rule(
        input('2026-12-15', {
          kind: 'moreServings',
          servings: 6
        }),
        [
          on('2026-12-15', fromFreezer('m1'))
        ]
      )
    ).toBe('eventKindsClash')
    expect(
      rule(
        input('2026-12-15', {
          kind: 'noDinner'
        }),
        [
          on('2026-12-16', fromDay('2026-12-15'))
        ]
      )
    ).toBe('leftoversSourceInUse')
    expect(
      rule(input('2026-12-16', fromDay('2026-12-15')), [
        on('2026-12-15', {
          kind: 'noDinner'
        })
      ])
    ).toBe('leftoversSourceNotCooking')
    expect(
      rule(input('2026-12-17', fromFreezer('m1')), [
        on('2026-12-16', fromFreezer('m1'))
      ])
    ).toBe('mealReserved')
    expect(
      rule(
        input('2026-12-15', {
          kind: 'moreServings',
          servings: 6
        }),
        []
      )
    ).toBeUndefined()
  })

  it('checks the rules in the backend’s order', () => {
    // The day already has the kind, and it clashes too: the first wins.
    expect(
      conflictOf(
        input('2026-12-15', {
          kind: 'noDinner'
        }),
        [
          on('2026-12-15', {
            kind: 'noDinner'
          }),
          on('2026-12-15', {
            kind: 'special',
            tag: 'Fest'
          }),
          on('2026-12-16', fromDay('2026-12-15'))
        ]
      )?.code
    ).toBe('eventKindTaken')
    // It clashes, and the day is a source: the clash comes first.
    expect(
      conflictOf(
        input('2026-12-15', {
          kind: 'noDinner'
        }),
        [
          on('2026-12-15', {
            kind: 'special',
            tag: 'Fest'
          }),
          on('2026-12-16', fromDay('2026-12-15'))
        ]
      )?.code
    ).toBe('eventKindsClash')
  })
})

describe('event and plan mocks', () => {
  const base = 'http://api.test/api/v1'
  const json = (method: string, body?: unknown) => ({
    method,
    headers: {
      'Content-Type': 'application/json'
    },
    body: body === undefined ? undefined : JSON.stringify(body)
  })

  it('re-proposes the day when an event changes', async () => {
    const recipes = seedRecipes()
    const plans = createPlanMockHandler({
      recipes: () => recipes,
      settings: () => settings,
      events: () => events.events()
    })
    const events = createEventMockHandler({
      recipes: () => recipes,
      onChange: (dates, before) => plans.followEvents(dates, before)
    })
    const firstDay = addDays(today(), 1)
    await plans(
      new Request(
        `${base}/plans`,
        json('POST', {
          firstDay,
          lastDay: addDays(firstDay, 2)
        })
      )
    )

    const created = await events(
      new Request(
        `${base}/events`,
        json('POST', {
          date: firstDay,
          kind: 'noDinner',
          note: '  '
        })
      )
    )
    expect(created?.status).toBe(201)
    const saved = (await created?.json()) as PlanEvent
    expect(saved.note).toBeNull()

    const current = async () =>
      (await (await plans(new Request(`${base}/plans/current`)))?.json()) as {
        draft: {
          days: {
            dinner: unknown
          }[]
        }
      }
    expect((await current()).draft.days[0].dinner).toBeNull()

    const conflict = await events(
      new Request(
        `${base}/events`,
        json('POST', {
          date: firstDay,
          kind: 'moreServings',
          servings: 6,
          note: null
        })
      )
    )
    expect(conflict?.status).toBe(409)

    const removed = await events(
      new Request(`${base}/events/${saved.id}`, json('DELETE'))
    )
    expect(removed?.status).toBe(200)
    expect(await removed?.json()).toEqual({
      unusedBought: null
    })
    expect((await current()).draft.days[0].dinner).not.toBeNull()

    const listed = await events(
      new Request(`${base}/events?from=${firstDay}&to=${addDays(firstDay, 2)}`)
    )
    expect(await listed?.json()).toEqual([])
  })
})
