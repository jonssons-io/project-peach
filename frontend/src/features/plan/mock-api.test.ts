import { describe, expect, it, vi } from 'vitest'
import {
  ING_BROCCOLI,
  ING_GRADDE,
  ING_RIS,
  REC_A,
  REC_B,
  REC_FLASKFILE,
  REC_KOTTFARSSAS,
  REC_WRAPS
} from '@/api/mock-ids'
import { seedPacks } from '@/features/freezer/mock-api'
import { seedData } from '@/features/ingredients/mock-api'
import type { PreferredSide, SideRef } from '@/features/recipes/api'
import { seedRecipes } from '@/features/recipes/mock-api'
import { planSide } from '@/features/recipes/sides'
import { DEFAULT_SETTINGS } from '@/features/settings/settings'
import type { CurrentPlans, Plan, PlanDay, PlanLengthSuggestion } from './api'
import { addDays, today } from './dates'
import type { PlanEvent } from './events-api'
import {
  createPlanMockHandler,
  generateDays,
  invalidPeriod,
  plannedMealId
} from './mock-api'

const settings = {
  ...DEFAULT_SETTINGS,
  recipeGapDays: 2,
  defaultServings: 3
}

describe('generateDays', () => {
  it('fills every day at the default servings, keeping the recipe gap', () => {
    const days = generateDays(
      {
        firstDay: '2026-12-14',
        lastDay: '2026-12-22'
      },
      {
        recipes: seedRecipes(),
        settings: {
          ...settings,
          recipeGapDays: 3
        },
        earlier: [],
        random: () => 0
      }
    )
    expect(days).toHaveLength(9)
    // Two ordinary mains (Baconwraps is tagged Fest) and a three-day gap: a
    // recipe can come back three days later, so two days are filled, then
    // one is empty, and again.
    expect(days.map((d) => d.dinner?.servings ?? null)).toEqual([
      3,
      3,
      null,
      3,
      3,
      null,
      3,
      3,
      null
    ])
    expect(days[3].dinner?.recipeId).toBe(days[0].dinner?.recipeId)
  })

  it('never plans a side recipe as a dinner', () => {
    const recipes = seedRecipes()
    const sides = recipes.filter((r) => r.isSide).map((r) => r.id)
    expect(sides.length).toBeGreaterThan(0)
    const days = generateDays(
      {
        firstDay: '2026-12-14',
        lastDay: '2027-01-24'
      },
      {
        recipes,
        settings: {
          ...settings,
          recipeGapDays: 0
        },
        earlier: [],
        random: Math.random
      }
    )
    expect(days.some((d) => sides.includes(d.dinner?.recipeId ?? ''))).toBe(
      false
    )
  })

  it('leaves a day empty when no recipe passes the gap', () => {
    const days = generateDays(
      {
        firstDay: '2026-12-14',
        lastDay: '2026-12-17'
      },
      {
        recipes: seedRecipes(),
        settings: {
          ...settings,
          recipeGapDays: 14
        },
        earlier: [],
        random: () => 0
      }
    )
    expect(days.map((d) => d.dinner === null)).toEqual([
      false,
      false,
      true,
      true
    ])
  })
})

describe('sides (#73)', () => {
  const period = {
    firstDay: '2026-12-14',
    lastDay: '2026-12-15'
  }
  const base = seedRecipes()
  const main = (id: string, sides: PreferredSide[], lines = base[0].lines) => ({
    ...base[0],
    id,
    name: id,
    lines,
    mainProteinIngredientId: null,
    sides
  })
  const broccoli: PreferredSide = {
    kind: 'ingredient',
    ingredientId: ING_BROCCOLI,
    always: false,
    amount: 400
  }
  const rice: PreferredSide = {
    kind: 'ingredient',
    ingredientId: ING_RIS,
    always: false,
    amount: 300
  }
  /** The plain side as a dinner for the default servings answers it. */
  const served = (side: PreferredSide) =>
    planSide(side, base[0], settings.defaultServings, false)
  const always = (side: PreferredSide): PreferredSide => ({
    ...side,
    always: true
  })

  it('gives each dinner one of its varied sides, preferring one the plan already needs', () => {
    // The main itself needs broccoli, so broccoli beats rice every time,
    // whatever the random pick.
    const recipes = [
      main(
        REC_A,
        [
          rice,
          broccoli
        ],
        [
          {
            ingredientId: ING_BROCCOLI,
            amount: 100
          }
        ]
      )
    ]
    for (const random of [
      () => 0,
      () => 0.99
    ]) {
      const days = generateDays(period, {
        recipes,
        settings: {
          ...settings,
          recipeGapDays: 0
        },
        earlier: [],
        random
      })
      expect(days.map((d) => d.dinner?.sides)).toEqual([
        [
          served(broccoli)
        ],
        [
          served(broccoli)
        ]
      ])
    }
  })

  it('serves every always side, whose ingredients count as needed (#338)', () => {
    const noBroccoli = [
      {
        ingredientId: ING_GRADDE,
        amount: 100
      }
    ]
    // The second dinner always has broccoli, so the first picks it too.
    const recipes = [
      main(
        REC_A,
        [
          rice,
          broccoli
        ],
        noBroccoli
      ),
      main(
        REC_B,
        [
          always(broccoli)
        ],
        noBroccoli
      )
    ]
    const keep = new Map([
      [
        period.firstDay,
        REC_A
      ],
      [
        period.lastDay,
        REC_B
      ]
    ])
    for (const random of [
      () => 0,
      () => 0.99
    ]) {
      const days = generateDays(period, {
        recipes,
        settings,
        earlier: [],
        keep,
        random
      })
      expect(days.map((d) => d.dinner?.sides)).toEqual([
        [
          served(broccoli)
        ],
        [
          served(always(broccoli))
        ]
      ])
    }
  })

  it('keeps an always side the household took off the day (#338)', () => {
    const days = generateDays(period, {
      recipes: [
        main(REC_A, [
          always(broccoli),
          always(rice)
        ])
      ],
      settings: {
        ...settings,
        recipeGapDays: 0
      },
      earlier: [],
      sides: new Map([
        [
          period.firstDay,
          {
            recipeId: REC_A,
            sides: [
              always(rice)
            ]
          }
        ]
      ])
    })
    expect(days.map((d) => d.dinner?.sides)).toEqual([
      [
        served(always(rice))
      ],
      [
        served(always(broccoli)),
        served(always(rice))
      ]
    ])
  })

  it('has no side for a recipe without sides, and keeps a side with its recipe', () => {
    const recipes = [
      main(REC_A, [
        rice,
        broccoli
      ]),
      main(REC_B, [])
    ]
    const days = generateDays(period, {
      recipes,
      settings,
      earlier: [],
      keep: new Map([
        [
          period.firstDay,
          REC_A
        ],
        [
          period.lastDay,
          REC_B
        ]
      ]),
      sides: new Map([
        [
          period.firstDay,
          {
            recipeId: REC_A,
            sides: [
              rice
            ]
          }
        ]
      ]),
      random: () => 0.99
    })
    expect(days.map((d) => d.dinner?.sides)).toEqual([
      [
        served(rice)
      ],
      []
    ])
  })

  it('makes a plain side anew on a leftovers day, each day for its own servings (#341)', () => {
    const days = generateDays(period, {
      recipes: [
        main(REC_A, [
          broccoli
        ])
      ],
      settings,
      earlier: [],
      events: [
        {
          id: 'ev-1',
          date: period.lastDay,
          note: null,
          kind: 'needLeftovers',
          source: {
            from: 'day',
            date: period.firstDay
          }
        }
      ]
    })
    expect(days[1].dinner?.leftoversOf).toBe(period.firstDay)
    expect(days.map((d) => d.dinner?.sides)).toEqual([
      // 400 g for four, on two dinners for three.
      [
        served(broccoli)
      ],
      [
        served(broccoli)
      ]
    ])
  })
})

describe('leftover days (#71)', () => {
  const leftoverSettings = {
    ...settings,
    recipeGapDays: 0,
    alwaysMakeLeftovers: true
  }
  // Fläskfilé is leftover friendly but not freezable; Köttfärssås is both.
  // random 0 picks the first main that passes.
  const period = {
    firstDay: '2026-12-14',
    lastDay: '2026-12-17'
  }
  const summary = (days: PlanDay[]) =>
    days.map((d) => [
      d.dinner?.recipeId,
      d.dinner?.servings,
      d.dinner?.leftoversOf ?? null,
      d.dinner?.extra?.use ?? null
    ])

  it('sends a non-freezable dinner’s extra to the next free day', () => {
    const days = generateDays(period, {
      recipes: seedRecipes(),
      settings: leftoverSettings,
      earlier: [],
      random: () => 0
    })
    expect(summary(days)).toEqual([
      [
        REC_FLASKFILE,
        6,
        null,
        'day'
      ],
      [
        REC_FLASKFILE,
        3,
        '2026-12-14',
        null
      ],
      [
        REC_FLASKFILE,
        6,
        null,
        'day'
      ],
      [
        REC_FLASKFILE,
        3,
        '2026-12-16',
        null
      ]
    ])
    expect(days[0].dinner?.extra?.servings).toBe(3)
    // Leftovers days are exempt from the rules.
    expect(days[1].brokenRules).toEqual([])
  })

  it('sends a freezable dinner’s extra to the freezer', () => {
    const days = generateDays(period, {
      recipes: seedRecipes().filter((r) => r.id === REC_KOTTFARSSAS),
      settings: leftoverSettings,
      earlier: [],
      random: () => 0
    })
    expect(summary(days)[0]).toEqual([
      REC_KOTTFARSSAS,
      6,
      null,
      'freezer'
    ])
    expect(days[0].dinner?.extra?.servings).toBe(3)
    expect(days.some((d) => d.dinner?.leftoversOf)).toBe(false)
  })

  it('cooks no extra with the setting off, and skips days with a condition', () => {
    const off = generateDays(period, {
      recipes: seedRecipes(),
      settings: {
        ...leftoverSettings,
        alwaysMakeLeftovers: false
      },
      earlier: [],
      random: () => 0
    })
    expect(off.some((d) => d.dinner?.leftoversOf)).toBe(false)
    expect(off[0].dinner?.extra).toEqual({
      use: 'none',
      servings: 0,
      date: null
    })
    // Within the fridge window: the 14th's leftovers skip the 15th, which
    // has a condition, and go to the 16th; the 15th's go to the 17th.
    const days = generateDays(period, {
      recipes: seedRecipes(),
      settings: leftoverSettings,
      earlier: [],
      events: [
        {
          id: 'e1',
          date: '2026-12-15',
          kind: 'limitedTime',
          maxMinutes: 120,
          note: null
        }
      ],
      random: () => 0
    })
    expect(days.map((d) => d.dinner?.leftoversOf ?? null)).toEqual([
      null,
      null,
      '2026-12-14',
      '2026-12-15'
    ])
  })

  it('lists the boxes to freeze, and a later day can eat one', async () => {
    let events: PlanEvent[] = []
    const handle = createPlanMockHandler({
      recipes: () => seedRecipes().filter((r) => r.id === REC_KOTTFARSSAS),
      settings: () => leftoverSettings,
      events: () => events,
      meals: () => handle.plannedMeals()
    })
    const call = async (path: string, method = 'GET', body?: unknown) =>
      (await handle(
        new Request(`http://localhost${path}`, {
          method,
          body: body === undefined ? undefined : JSON.stringify(body)
        })
      )) as Response
    const first = today()
    const plan = (await (
      await call('/api/v1/plans', 'POST', {
        firstDay: first,
        lastDay: addDays(first, 3)
      })
    ).json()) as Plan
    expect(handle.plannedMeals().map((m) => m.plannedFrom)).toEqual(
      plan.days.map((d) => d.date)
    )
    expect(handle.plannedMeals()[0]).toMatchObject({
      id: plannedMealId(first),
      recipeId: REC_KOTTFARSSAS,
      servings: 3
    })

    // The last day eats the first day's box.
    events = [
      {
        id: 'e1',
        date: addDays(first, 3),
        kind: 'needLeftovers',
        source: {
          from: 'freezer',
          mealIds: [
            plannedMealId(first)
          ]
        },
        note: null
      }
    ]
    const read = (await (
      await call('/api/v1/plans/current')
    ).json()) as CurrentPlans
    expect(read.draft?.days[3].dinner?.fromFreezer).toEqual([
      {
        mealId: plannedMealId(first),
        recipeId: REC_KOTTFARSSAS,
        recipeName: 'Köttfärssås',
        servings: 3
      }
    ])
    // So the first day keeps freezing it.
    const refused = await call(
      `/api/v1/plans/${plan.id}/days/${first}/extra`,
      'PUT',
      {
        use: 'none'
      }
    )
    expect(refused.status).toBe(409)
  })

  it('takes a dinner away, and keeps the day empty', async () => {
    const handle = createPlanMockHandler({
      recipes: () => seedRecipes(),
      settings: () => DEFAULT_SETTINGS,
      events: () => []
    })
    const call = async (path: string, method = 'GET', body?: unknown) =>
      (await handle(
        new Request(`http://localhost${path}`, {
          method,
          body: body === undefined ? undefined : JSON.stringify(body)
        })
      )) as Response
    const first = today()
    const plan = (await (
      await call('/api/v1/plans', 'POST', {
        firstDay: first,
        lastDay: addDays(first, 2)
      })
    ).json()) as Plan
    const date = addDays(first, 1)
    const cleared = (await (
      await call(`/api/v1/plans/${plan.id}/days/${date}/dinner`, 'DELETE')
    ).json()) as Plan
    expect(cleared.days[1]).toMatchObject({
      dinner: null,
      noSuitableOption: null
    })
    expect(cleared.days[0].dinner?.recipeId).toBe(plan.days[0].dinner?.recipeId)
    // It stays empty when the plan is read again.
    const read = (await (
      await call('/api/v1/plans/current')
    ).json()) as CurrentPlans
    expect(read.draft?.days[1].dinner).toBeNull()
  })

  describe('in the handler', () => {
    async function setUp() {
      // The plan is made from Fläskfilé alone, so every other day eats
      // leftovers; Köttfärssås is added afterwards to pick or re-roll.
      const all = seedRecipes()
      let recipes = all.filter((r) => r.id === REC_FLASKFILE)
      const handle = createPlanMockHandler({
        recipes: () => recipes,
        settings: () => leftoverSettings,
        events: () => []
      })
      const call = async (path: string, method = 'GET', body?: unknown) => {
        const response = await handle(
          new Request(`http://localhost${path}`, {
            method,
            body: body === undefined ? undefined : JSON.stringify(body)
          })
        )
        if (!response) throw new Error(`${method} ${path} was not handled`)
        return response
      }
      const plan = (await (
        await call('/api/v1/plans', 'POST', {
          firstDay: today(),
          lastDay: addDays(today(), 3)
        })
      ).json()) as Plan
      recipes = all.filter(
        (r) => r.id === REC_FLASKFILE || r.id === REC_KOTTFARSSAS
      )
      const dayCall = (
        date: string,
        what: string,
        method: string,
        body?: unknown
      ) => call(`/api/v1/plans/${plan.id}/days/${date}/${what}`, method, body)
      return {
        call,
        dayCall,
        plan
      }
    }
    const dayOf = (plan: Plan, date: string) =>
      plan.days.find((d) => d.date === date)

    it('keeps the choice on later reads, and changes it per dinner', async () => {
      const { call, dayCall, plan } = await setUp()
      const first = today()
      expect(dayOf(plan, addDays(first, 1))?.dinner?.leftoversOf).toBe(first)

      const read = (await (
        await call('/api/v1/plans/current')
      ).json()) as CurrentPlans
      expect(
        read.draft && dayOf(read.draft, addDays(first, 1))?.dinner?.leftoversOf
      ).toBe(first)

      // The third day cooks for the fourth, so it can't eat (422, #254).
      expect(
        (
          await dayCall(first, 'extra', 'PUT', {
            use: 'day',
            date: addDays(first, 2)
          })
        ).status
      ).toBe(422)
      await dayCall(addDays(first, 2), 'extra', 'PUT', {
        use: 'none'
      })

      // Two days later instead: the next day cooks again.
      const later = (await (
        await dayCall(first, 'extra', 'PUT', {
          use: 'day',
          date: addDays(first, 2)
        })
      ).json()) as Plan
      expect(dayOf(later, addDays(first, 1))?.dinner?.leftoversOf).toBeNull()
      expect(dayOf(later, addDays(first, 2))?.dinner?.leftoversOf).toBe(first)

      const none = (await (
        await dayCall(first, 'extra', 'PUT', {
          use: 'none'
        })
      ).json()) as Plan
      expect(dayOf(none, first)?.dinner).toMatchObject({
        servings: 3,
        extra: {
          use: 'none',
          servings: 0,
          date: null
        }
      })
      expect(none.days.some((d) => d.dinner?.leftoversOf === first)).toBe(false)
    })

    it('refuses a day outside the window and the freezer for a recipe that can’t be frozen', async () => {
      const { dayCall } = await setUp()
      const first = today()
      expect(
        (
          await dayCall(first, 'extra', 'PUT', {
            use: 'day',
            date: addDays(first, 3)
          })
        ).status
      ).toBe(422)
      expect(
        (
          await dayCall(first, 'extra', 'PUT', {
            use: 'freezer'
          })
        ).status
      ).toBe(422)
    })

    it('makes a leftovers day a cooking day when a recipe is picked for it', async () => {
      const { dayCall } = await setUp()
      const first = today()
      const plan = (await (
        await dayCall(addDays(first, 1), 'dinner', 'PUT', {
          recipeId: REC_KOTTFARSSAS
        })
      ).json()) as Plan
      expect(dayOf(plan, addDays(first, 1))?.dinner).toMatchObject({
        recipeId: REC_KOTTFARSSAS,
        leftoversOf: null
      })
      // The cooking day keeps no extra; the window had no other free day.
      expect(dayOf(plan, first)?.dinner).toMatchObject({
        servings: 3,
        extra: {
          use: 'none'
        }
      })
    })

    it('re-rolls a leftovers day into a cooking day', async () => {
      const { dayCall, plan: started } = await setUp()
      const date = addDays(today(), 1)
      const response = await dayCall(date, 'reroll', 'POST')
      expect(response.status).toBe(200)
      const plan = (await response.json()) as Plan
      expect(dayOf(plan, date)?.dinner?.leftoversOf).toBeNull()
      expect(dayOf(plan, date)?.dinner?.recipeId).not.toBe(
        dayOf(started, date)?.dinner?.recipeId
      )
    })
  })
})

describe('invalidPeriod', () => {
  it('accepts today to 42 days and refuses the rest', () => {
    const t = '2026-12-08'
    expect(
      invalidPeriod(
        {
          firstDay: t,
          lastDay: addDays(t, 41)
        },
        t
      )
    ).toBeUndefined()
    expect(
      invalidPeriod(
        {
          firstDay: t,
          lastDay: addDays(t, 42)
        },
        t
      )
    ).toMatch('42')
    expect(
      invalidPeriod(
        {
          firstDay: addDays(t, -1),
          lastDay: t
        },
        t
      )
    ).toMatch('before today')
    expect(
      invalidPeriod(
        {
          firstDay: t,
          lastDay: addDays(t, -1)
        },
        t
      )
    ).toMatch('before firstDay')
  })
})

describe('createPlanMockHandler', () => {
  function mock() {
    const handle = createPlanMockHandler({
      recipes: seedRecipes,
      settings: () => settings
    })
    return async (path: string, method = 'GET', body?: unknown) => {
      const response = await handle(
        new Request(`http://localhost${path}`, {
          method,
          body: body === undefined ? undefined : JSON.stringify(body)
        })
      )
      if (!response) throw new Error(`${method} ${path} was not handled`)
      return response
    }
  }

  it('starts a draft and confirms it', async () => {
    const call = mock()
    const period = {
      firstDay: today(),
      lastDay: addDays(today(), 6)
    }

    const started = await call('/api/v1/plans', 'POST', period)
    expect(started.status).toBe(201)
    const draft = (await started.json()) as Plan
    expect(draft.status).toBe('draft')
    expect(draft.days).toHaveLength(7)

    const confirmed = await call(`/api/v1/plans/${draft.id}/confirm`, 'POST')
    expect(((await confirmed.json()) as Plan).status).toBe('active')

    const current = (await (
      await call('/api/v1/plans/current')
    ).json()) as CurrentPlans
    expect(current.draft).toBeNull()
    expect(current.active?.id).toBe(draft.id)
  })

  it('gives plans UUID ids, and the draft keepLaterDinners (#84)', async () => {
    const call = mock()
    const started = await call('/api/v1/plans', 'POST', {
      firstDay: today(),
      lastDay: addDays(today(), 2),
      keepLaterDinners: false
    })
    const draft = (await started.json()) as Plan
    expect(draft.id).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-/)
    expect(draft.keepLaterDinners).toBe(false)
    const confirmed = await call(`/api/v1/plans/${draft.id}/confirm`, 'POST')
    expect(((await confirmed.json()) as Plan).keepLaterDinners).toBeNull()
  })

  it('drops a draft once its last day has passed (#84)', async () => {
    vi.useFakeTimers({
      toFake: [
        'Date'
      ]
    })
    try {
      const call = mock()
      await call('/api/v1/plans', 'POST', {
        firstDay: today(),
        lastDay: addDays(today(), 1)
      })
      vi.setSystemTime(new Date(Date.now() + 3 * 24 * 60 * 60 * 1000))
      const current = (await (
        await call('/api/v1/plans/current')
      ).json()) as CurrentPlans
      expect(current.draft).toBeNull()
    } finally {
      vi.useRealTimers()
    }
  })

  it('suggests a plan length from the freezer, less what the active plan claims (#74)', async () => {
    const handle = createPlanMockHandler({
      recipes: seedRecipes,
      ingredients: () => seedData().ingredients,
      packs: () => seedPacks(),
      settings: () => settings
    })
    const suggestion = async () => {
      const response = await handle(
        new Request('http://localhost/api/v1/plans/length-suggestion')
      )
      return (await response?.json()) as PlanLengthSuggestion
    }

    const before = await suggestion()
    expect(before.freezerDinners).toBeGreaterThan(0)
    expect(before.days).toBe(before.freezerDinners)

    // A confirmed week takes its packs out of the count.
    const started = await handle(
      new Request('http://localhost/api/v1/plans', {
        method: 'POST',
        body: JSON.stringify({
          firstDay: today(),
          lastDay: addDays(today(), 6),
          keepLaterDinners: true
        })
      })
    )
    const draft = (await started?.json()) as Plan
    expect((await suggestion()).freezerDinners).toBe(before.freezerDinners)
    await handle(
      new Request(`http://localhost/api/v1/plans/${draft.id}/confirm`, {
        method: 'POST'
      })
    )
    expect((await suggestion()).freezerDinners).toBeLessThan(
      before.freezerDinners
    )
  })

  async function confirmPlan(
    call: ReturnType<typeof mock>,
    firstDay: string,
    lastDay: string,
    keepLaterDinners = true
  ) {
    const started = await call('/api/v1/plans', 'POST', {
      firstDay,
      lastDay,
      keepLaterDinners
    })
    expect(started.status).toBe(201)
    const draft = (await started.json()) as Plan
    const confirmed = await call(`/api/v1/plans/${draft.id}/confirm`, 'POST')
    expect(confirmed.status).toBe(200)
    return (await (await call('/api/v1/plans/current')).json()) as CurrentPlans
  }

  it('merges the next plan into the current one (#85)', async () => {
    const call = mock()
    const first = await confirmPlan(call, today(), addDays(today(), 6))
    const current = await confirmPlan(
      call,
      addDays(today(), 7),
      addDays(today(), 13)
    )
    expect(current.active).toMatchObject({
      id: first.active?.id,
      firstDay: today(),
      lastDay: addDays(today(), 13)
    })
    expect(current.active?.days).toHaveLength(14)
  })

  it('keeps later dinners around an overlapping plan by default (#85)', async () => {
    const call = mock()
    const first = await confirmPlan(call, today(), addDays(today(), 13))
    const later = first.active?.days.slice(9)
    const current = await confirmPlan(
      call,
      addDays(today(), 5),
      addDays(today(), 8)
    )
    expect(current.active?.firstDay).toBe(today())
    expect(current.active?.lastDay).toBe(addDays(today(), 13))
    expect(current.active?.days.slice(9)).toEqual(later)
  })

  it('removes later dinners when they are not kept (#85)', async () => {
    const call = mock()
    await confirmPlan(call, today(), addDays(today(), 13))
    const current = await confirmPlan(
      call,
      addDays(today(), 5),
      addDays(today(), 8),
      false
    )
    expect(current.active?.lastDay).toBe(addDays(today(), 8))
    expect(current.active?.days).toHaveLength(9)
  })

  it('discards a draft', async () => {
    const call = mock()
    const started = await call('/api/v1/plans', 'POST', {
      firstDay: today(),
      lastDay: today()
    })
    const draft = (await started.json()) as Plan
    const discarded = await call(`/api/v1/plans/${draft.id}`, 'DELETE')
    expect(discarded.status).toBe(204)
    const current = (await (
      await call('/api/v1/plans/current')
    ).json()) as CurrentPlans
    expect(current.draft).toBeNull()
  })

  describe('plan editing (#67)', () => {
    const day = (offset: number, recipeId: string | null) => ({
      date: addDays(today(), offset),
      dinner: recipeId
        ? {
            recipeId,
            recipeName: 'Recept',
            servings: 3,
            leftoversOf: null,
            fromFreezer: [],
            packs: [],
            sides: [],
            extra: null
          }
        : null,
      noSuitableOption: null,
      brokenRules: [],
      swapDates: []
    })
    const draft: NonNullable<CurrentPlans['draft']> = {
      id: 'plan-edit',
      firstDay: today(),
      lastDay: addDays(today(), 3),
      status: 'draft',
      keepLaterDinners: true,
      keepHandAddedDinners: true,
      days: [
        day(0, REC_FLASKFILE),
        day(1, REC_KOTTFARSSAS),
        day(2, null),
        day(3, REC_FLASKFILE)
      ]
    }
    function editMock(gap = 2, events: PlanEvent[] = []) {
      const handle = createPlanMockHandler({
        recipes: seedRecipes,
        settings: () => ({
          ...settings,
          recipeGapDays: gap
        }),
        events: () => events,
        plans: {
          active: null,
          draft
        }
      })
      return async (path: string, body?: unknown) => {
        const response = await handle(
          new Request(`http://localhost/api/v1/plans/plan-edit${path}`, {
            method: 'POST',
            body: body === undefined ? undefined : JSON.stringify(body)
          })
        )
        if (!response) throw new Error(`${path} was not handled`)
        return response
      }
    }
    const recipesOf = (plan: Plan) =>
      plan.days.map((d) => d.dinner?.recipeId ?? null)

    it('replaces the dinner of a filled day with a picked recipe', async () => {
      const handle = createPlanMockHandler({
        recipes: seedRecipes,
        settings: () => settings,
        events: () => [],
        plans: {
          active: null,
          draft
        }
      })
      const response = await handle(
        new Request(
          `http://localhost/api/v1/plans/plan-edit/days/${addDays(today(), 1)}/dinner`,
          {
            method: 'PUT',
            body: JSON.stringify({
              recipeId: REC_WRAPS
            })
          }
        )
      )
      expect(response?.status).toBe(200)
      const plan = (await response?.json()) as Plan
      expect(recipesOf(plan)).toEqual([
        REC_FLASKFILE,
        REC_WRAPS,
        null,
        REC_FLASKFILE
      ])
    })

    it('swaps two days and shows the rules the swap breaks', async () => {
      const call = editMock()
      const response = await call('/swap', {
        from: addDays(today(), 1),
        to: addDays(today(), 3)
      })
      expect(response.status).toBe(200)
      const plan = (await response.json()) as Plan
      expect(recipesOf(plan)).toEqual([
        REC_FLASKFILE,
        REC_FLASKFILE,
        null,
        REC_KOTTFARSSAS
      ])
      // Fläskfilé two days running breaks the two-day recipe gap.
      expect(plan.days.map((d) => d.brokenRules)).toEqual([
        [
          {
            rule: 'recipeGap'
          }
        ],
        [
          {
            rule: 'recipeGap'
          }
        ],
        [],
        []
      ])
    })

    it('moves a dinner to an empty day, leaving its day unflagged', async () => {
      const plan = (await (
        await editMock()('/swap', {
          from: addDays(today(), 1),
          to: addDays(today(), 2)
        })
      ).json()) as Plan
      expect(recipesOf(plan)).toEqual([
        REC_FLASKFILE,
        null,
        REC_KOTTFARSSAS,
        REC_FLASKFILE
      ])
      expect(plan.days[1].noSuitableOption).toBeNull()
    })

    it('refuses to swap a day an event decides', async () => {
      const call = editMock(2, [
        {
          id: 'ev-1',
          date: addDays(today(), 3),
          note: null,
          kind: 'noDinner'
        }
      ])
      const response = await call('/swap', {
        from: addDays(today(), 1),
        to: addDays(today(), 3)
      })
      expect(response.status).toBe(422)
    })

    it('changes and removes a day’s sides, and refuses what the recipe hasn’t (#73, #338)', async () => {
      const recipes = seedRecipes()
      const handle = createPlanMockHandler({
        recipes: () => recipes,
        settings: () => settings,
        plans: {
          active: null,
          draft
        }
      })
      const put = async (sides: SideRef[]) => {
        const response = await handle(
          new Request(
            `http://localhost/api/v1/plans/plan-edit/days/${addDays(today(), 1)}/sides`,
            {
              method: 'PUT',
              body: JSON.stringify({
                sides
              })
            }
          )
        )
        if (!response) throw new Error('not handled')
        return response
      }
      // Köttfärssås has broccoli as its only side.
      const broccoli: SideRef = {
        kind: 'ingredient',
        ingredientId: ING_BROCCOLI
      }
      const changed = (await (
        await put([
          broccoli
        ])
      ).json()) as Plan
      // Sent by its id, answered with the amount for the dinner's servings.
      expect(changed.days[1].dinner?.sides).toEqual([
        {
          ...broccoli,
          always: true,
          amount: 300,
          leftovers: false,
          needsCooking: false,
          canBeLeftovers: false
        }
      ])
      const removed = (await (await put([])).json()) as Plan
      expect(removed.days[1].dinner?.sides).toEqual([])
      const refused = async (sides: SideRef[]) =>
        expect((await put(sides)).status).toBe(422)
      await refused([
        {
          kind: 'ingredient',
          ingredientId: ING_RIS
        }
      ])
      await refused([
        broccoli,
        broccoli
      ])
      // Two varied sides on one day.
      const sauce = recipes.find((r) => r.id === REC_KOTTFARSSAS)
      if (!sauce) throw new Error('no recipe')
      const varied = [
        ING_BROCCOLI,
        ING_RIS
      ].map((ingredientId) => ({
        kind: 'ingredient' as const,
        ingredientId,
        always: false,
        amount: 300
      }))
      sauce.sides = varied
      await refused(varied)
      expect((await put(varied.slice(1))).status).toBe(200)

      // An always side made varied on the recipe stays beside the other one,
      // and one the day hasn't still can't join (#337).
      const [first, second] = varied
      sauce.sides = [
        {
          ...first,
          always: true
        },
        second
      ]
      expect((await put(varied)).status).toBe(200)
      const cream = {
        ...first,
        ingredientId: ING_GRADDE
      }
      sauce.sides = [
        ...varied,
        cream
      ]
      const both = (await (await put(varied)).json()) as Plan
      expect(both.days[1].dinner?.sides).toHaveLength(2)
      await refused([
        ...varied,
        cream
      ])
      // Taken off the recipe, it's gone from the day, with nothing instead.
      sauce.sides = [
        second,
        cream
      ]
      const left = (await (
        await put([
          second
        ])
      ).json()) as Plan
      expect(left.days[1].dinner?.sides).toHaveLength(1)

      // One stored before sides had amounts is still planned (#346).
      sauce.sides = [
        {
          ...first,
          amount: null
        }
      ]
      const without = (await (
        await put([
          first
        ])
      ).json()) as Plan
      expect(without.days[1].dinner?.sides).toEqual([
        {
          ...first,
          amount: null,
          leftovers: false,
          needsCooking: false,
          canBeLeftovers: false
        }
      ])
    })

    it('changes the sides of a leftovers day and a freezer day (#341)', async () => {
      const day = (n: number) => addDays(today(), n)
      const handle = createPlanMockHandler({
        recipes: seedRecipes,
        settings: () => settings,
        meals: () => [
          {
            id: 'm1',
            recipeId: REC_KOTTFARSSAS,
            servings: 2,
            addedOn: '2026-11-01',
            plannedFor: day(3),
            plannedFrom: null
          }
        ],
        events: () => [
          {
            id: 'e1',
            date: day(2),
            note: null,
            kind: 'needLeftovers',
            source: {
              from: 'day',
              date: day(1)
            }
          },
          {
            id: 'e2',
            date: day(3),
            note: null,
            kind: 'needLeftovers',
            source: {
              from: 'freezer',
              mealIds: [
                'm1'
              ]
            }
          }
        ]
      })
      const send = async (path: string, init?: RequestInit) => {
        const response = await handle(
          new Request(`http://localhost/api/v1/plans${path}`, init)
        )
        if (!response) throw new Error('not handled')
        return response
      }
      const started = await send('', {
        method: 'POST',
        body: JSON.stringify({
          firstDay: day(1),
          lastDay: day(4)
        })
      })
      const planned = (await started.json()) as Plan
      const put = (date: string) =>
        send(`/${planned.id}/days/${date}/sides`, {
          method: 'PUT',
          body: JSON.stringify({
            sides: []
          })
        })
      expect(planned.days[1].dinner?.leftoversOf).toBe(day(1))
      expect(planned.days[2].dinner?.fromFreezer).toHaveLength(1)
      expect(planned.days[2].dinner?.sides).toHaveLength(1)
      for (const index of [
        1,
        2
      ]) {
        const answer = await put(day(index + 1))
        expect(answer.status).toBe(200)
        expect(
          ((await answer.json()) as Plan).days[index].dinner?.sides
        ).toEqual([])
      }
    })

    it('moves each dinner’s side with it in a swap (#73)', async () => {
      const broccoli: PreferredSide = {
        kind: 'ingredient',
        ingredientId: ING_BROCCOLI,
        always: true,
        amount: 600
      }
      // Köttfärssås has broccoli; Fläskfilé's side was removed.
      const withSide: typeof draft = {
        ...draft,
        days: draft.days.map((d, i) =>
          i === 1 && d.dinner
            ? {
                ...d,
                dinner: {
                  ...d.dinner,
                  sides: [
                    {
                      ...broccoli,
                      leftovers: false,
                      needsCooking: false,
                      canBeLeftovers: false
                    }
                  ],
                  extra: null
                }
              }
            : d
        )
      }
      const handle = createPlanMockHandler({
        recipes: seedRecipes,
        settings: () => settings,
        plans: {
          active: null,
          draft: withSide
        }
      })
      const response = await handle(
        new Request('http://localhost/api/v1/plans/plan-edit/swap', {
          method: 'POST',
          body: JSON.stringify({
            from: addDays(today(), 1),
            to: addDays(today(), 3)
          })
        })
      )
      const plan = (await response?.json()) as Plan
      expect(plan.days.map((d) => d.dinner?.sides ?? [])).toEqual([
        [],
        [],
        [],
        // 600 g for six servings, on a dinner for three.
        [
          {
            ...broccoli,
            amount: 300,
            leftovers: false,
            needsCooking: false,
            canBeLeftovers: false
          }
        ]
      ])
    })

    it('re-rolls a dinner to another passing recipe', async () => {
      const response = await editMock(0)(`/days/${today()}/reroll`)
      expect(response.status).toBe(200)
      const plan = (await response.json()) as Plan
      expect(plan.days[0].dinner?.recipeId).toBe(REC_KOTTFARSSAS)
      expect(recipesOf(plan).slice(1)).toEqual(recipesOf(draft).slice(1))
    })

    it('flags a special recipe on an ordinary day', () => {
      const days = generateDays(
        {
          firstDay: '2026-12-14',
          lastDay: '2026-12-14'
        },
        {
          recipes: seedRecipes(),
          settings,
          earlier: [],
          keep: new Map([
            [
              '2026-12-14',
              REC_WRAPS
            ]
          ])
        }
      )
      expect(days[0].brokenRules).toEqual([
        {
          rule: 'specialRecipe',
          tags: [
            'Fest'
          ]
        }
      ])
    })

    it('keeps the dinner when no other recipe passes', async () => {
      const call = editMock()
      const response = await call(`/days/${addDays(today(), 1)}/reroll`)
      expect(response.status).toBe(409)
    })
  })

  it('passes other requests on', async () => {
    const handle = createPlanMockHandler({
      recipes: seedRecipes
    })
    expect(
      await handle(new Request('http://localhost/api/v1/recipes'))
    ).toBeUndefined()
  })
})
