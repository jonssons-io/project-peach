import { describe, expect, it } from 'vitest'
import {
  ING_BROCCOLI,
  ING_RIS,
  REC_A,
  REC_B,
  REC_FLASKFILE,
  REC_KOTTFARSSAS,
  REC_WRAPS
} from '@/api/mock-ids'
import type { PreferredSide } from '@/features/recipes/api'
import { seedRecipes } from '@/features/recipes/mock-api'
import { DEFAULT_SETTINGS } from '@/features/settings/settings'
import type { CurrentPlans, Plan } from './api'
import { addDays, today } from './dates'
import type { PlanEvent } from './events-api'
import { createPlanMockHandler, generateDays, invalidPeriod } from './mock-api'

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
        settings,
        earlier: [],
        random: () => 0
      }
    )
    expect(days).toHaveLength(9)
    // Two ordinary mains (Baconwraps is tagged Fest) and a two-day gap: two
    // days filled, then one empty, and again.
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
    ingredientId: ING_BROCCOLI
  }
  const rice: PreferredSide = {
    kind: 'ingredient',
    ingredientId: ING_RIS
  }

  it('gives each dinner one of its sides, preferring one the plan already needs', () => {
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
      expect(days.map((d) => d.dinner?.side)).toEqual([
        broccoli,
        broccoli
      ])
    }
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
            side: rice
          }
        ]
      ]),
      random: () => 0.99
    })
    expect(days.map((d) => d.dinner?.side)).toEqual([
      rice,
      null
    ])
  })

  it('gives a leftovers day its cooking day’s side', () => {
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
    expect(days.map((d) => d.dinner?.side)).toEqual([
      broccoli,
      broccoli
    ])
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
            servings: 3,
            leftoversOf: null,
            fromFreezer: [],
            packs: [],
            side: null
          }
        : null,
      noSuitableOption: null,
      brokenRules: []
    })
    const draft: NonNullable<CurrentPlans['draft']> = {
      keepLaterDinners: true,
      id: 'plan-edit',
      firstDay: today(),
      lastDay: addDays(today(), 3),
      status: 'draft',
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

    it('changes and removes a day’s side, and refuses one the recipe hasn’t (#73)', async () => {
      const handle = createPlanMockHandler({
        recipes: seedRecipes,
        settings: () => settings,
        plans: {
          active: null,
          draft
        }
      })
      const put = async (side: PreferredSide | null) => {
        const response = await handle(
          new Request(
            `http://localhost/api/v1/plans/plan-edit/days/${addDays(today(), 1)}/side`,
            {
              method: 'PUT',
              body: JSON.stringify({
                side
              })
            }
          )
        )
        if (!response) throw new Error('not handled')
        return response
      }
      // Köttfärssås has broccoli as its only side.
      const broccoli: PreferredSide = {
        kind: 'ingredient',
        ingredientId: ING_BROCCOLI
      }
      const changed = (await (await put(broccoli)).json()) as Plan
      expect(changed.days[1].dinner?.side).toEqual(broccoli)
      const removed = (await (await put(null)).json()) as Plan
      expect(removed.days[1].dinner?.side).toBeNull()
      expect(
        (
          await put({
            kind: 'ingredient',
            ingredientId: ING_RIS
          })
        ).status
      ).toBe(422)
    })

    it('moves each dinner’s side with it in a swap (#73)', async () => {
      const broccoli: PreferredSide = {
        kind: 'ingredient',
        ingredientId: ING_BROCCOLI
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
                  side: broccoli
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
      expect(plan.days.map((d) => d.dinner?.side ?? null)).toEqual([
        null,
        null,
        null,
        broccoli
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
