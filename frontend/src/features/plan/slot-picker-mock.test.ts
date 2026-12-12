import { describe, expect, it } from 'vitest'
import { ING_FLASKFILE } from '@/api/mock-ids'
import { seedData } from '@/features/ingredients/mock-api'
import { seedRecipes } from '@/features/recipes/mock-api'
import { DEFAULT_SETTINGS } from '@/features/settings/settings'
import type { Plan, PlanDay } from './api'
import { addDays, today } from './dates'
import type { PlanEvent } from './events-api'
import { createPlanMockHandler, rankCandidates } from './mock-api'
import type { SlotCandidate } from './slot-picker-api'

const settings = {
  ...DEFAULT_SETTINGS,
  recipeGapDays: 2,
  defaultServings: 3,
  maxCookingMinutes: {
    ...DEFAULT_SETTINGS.maxCookingMinutes,
    tuesday: 30
  }
}

// Monday 14 December cooks Fläskfilé; Tuesday 15 December is empty.
const days: PlanDay[] = [
  {
    date: '2026-12-14',
    brokenRules: [],
    dinner: {
      recipeId: 'rec-flaskfile',
      servings: 3,
      leftoversOf: null,
      fromFreezer: [],
      side: null
    },
    noSuitableOption: null
  },
  {
    date: '2026-12-15',
    brokenRules: [],
    dinner: null,
    noSuitableOption: {
      reasons: []
    }
  }
]

describe('rankCandidates (#65)', () => {
  it('lists every main, fewest broken rules first, then A–Ö', () => {
    expect(
      rankCandidates(days, '2026-12-15', {
        recipes: seedRecipes(),
        settings,
        earlier: []
      })
    ).toEqual([
      {
        recipeId: 'rec-wraps',
        brokenRules: [
          {
            rule: 'specialRecipe',
            tags: [
              'Fest'
            ]
          }
        ]
      },
      {
        recipeId: 'rec-kottfarssas',
        brokenRules: [
          {
            rule: 'weekdayTime',
            maxMinutes: 30
          }
        ]
      },
      {
        recipeId: 'rec-flaskfile',
        brokenRules: [
          {
            rule: 'weekdayTime',
            maxMinutes: 30
          },
          {
            rule: 'recipeGap'
          }
        ]
      }
    ] satisfies SlotCandidate[])
  })

  it('on a special day, flags the recipes without its tag', () => {
    const events: PlanEvent[] = [
      {
        id: 'ev-1',
        date: '2026-12-15',
        note: null,
        kind: 'special',
        tag: 'fest'
      }
    ]
    const ranked = rankCandidates(days, '2026-12-15', {
      recipes: seedRecipes(),
      settings: DEFAULT_SETTINGS,
      earlier: [],
      events
    })
    expect(ranked[0]).toEqual({
      recipeId: 'rec-wraps',
      brokenRules: []
    })
    expect(
      ranked.slice(1).map((c) => c.brokenRules.map((r) => r.rule))
    ).toEqual([
      [
        'missingTag'
      ],
      // Fläskfilé is also cooked the day before.
      [
        'missingTag',
        'recipeGap'
      ]
    ])
  })

  it('names the recipe’s own protein for a protein gap, and filters by it', () => {
    const { ingredients } = seedData()
    const options = {
      recipes: seedRecipes(),
      settings: {
        ...DEFAULT_SETTINGS,
        recipeGapDays: 0
      },
      earlier: [],
      ingredients
    }
    const flaskfile = rankCandidates(days, '2026-12-15', {
      ...options,
      protein: ING_FLASKFILE
    })
    expect(flaskfile.map((c) => c.recipeId)).toEqual([
      'rec-flaskfile'
    ])
    expect(flaskfile[0].brokenRules).toContainEqual({
      rule: 'proteinGap',
      ingredientIds: [
        ING_FLASKFILE
      ]
    })
    expect(
      rankCandidates(days, '2026-12-15', {
        ...options,
        protein: 'none'
      })
    ).toEqual([])
  })
})

describe('the plan mock’s picker routes (#65)', () => {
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

  it('lists a day’s candidates and places one, clearing the flag', async () => {
    const call = mock()
    const draft = (await (
      await call('/api/v1/plans', 'POST', {
        firstDay: today(),
        lastDay: addDays(today(), 2)
      })
    ).json()) as Plan
    const date = addDays(today(), 1)

    const listed = (await (
      await call(`/api/v1/plans/${draft.id}/days/${date}/candidates`)
    ).json()) as SlotCandidate[]
    expect(listed.map((c) => c.recipeId).sort()).toEqual([
      'rec-flaskfile',
      'rec-kottfarssas',
      'rec-wraps'
    ])

    const placed = await call(
      `/api/v1/plans/${draft.id}/days/${date}/dinner`,
      'PUT',
      {
        recipeId: 'rec-wraps'
      }
    )
    expect(placed.status).toBe(200)
    const day = ((await placed.json()) as Plan).days.find(
      (d) => d.date === date
    )
    expect(day?.dinner).toMatchObject({
      recipeId: 'rec-wraps',
      servings: 3
    })
    expect(day?.noSuitableOption).toBeNull()
  })

  it('refuses a side recipe and an unknown plan', async () => {
    const call = mock()
    const draft = (await (
      await call('/api/v1/plans', 'POST', {
        firstDay: today(),
        lastDay: today()
      })
    ).json()) as Plan
    const side = await call(
      `/api/v1/plans/${draft.id}/days/${today()}/dinner`,
      'PUT',
      {
        recipeId: 'rec-rostad-broccoli'
      }
    )
    expect(side.status).toBe(422)
    const unknown = await call(`/api/v1/plans/nope/days/${today()}/candidates`)
    expect(unknown.status).toBe(404)
  })
})
