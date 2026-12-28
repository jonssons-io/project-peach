import { describe, expect, it } from 'vitest'
import {
  ING_BACON,
  ING_FLASKFILE,
  REC_FLASKFILE,
  REC_KOTTFARSSAS,
  REC_ROSTAD_BROCCOLI,
  REC_WRAPS
} from '@/api/mock-ids'
import type { FreezerPack } from '@/features/freezer/api'
import { seedData } from '@/features/ingredients/mock-api'
import { seedRecipes } from '@/features/recipes/mock-api'
import { DEFAULT_SETTINGS } from '@/features/settings/settings'
import type { CurrentPlans, Plan, PlanDay } from './api'
import { addDays, today } from './dates'
import type { SlotCandidate } from './days-api'
import type { PlanEvent } from './events-api'
import { createPlanMockHandler, rankCandidates } from './mock-api'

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
    swapDates: [],
    dinner: {
      recipeId: REC_FLASKFILE,
      recipeName: 'Recept',
      servings: 3,
      leftoversOf: null,
      fromFreezer: [],
      packs: [],
      sides: [],
      extra: null
    },
    noSuitableOption: null
  },
  {
    date: '2026-12-15',
    brokenRules: [],
    swapDates: [],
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
        recipeId: REC_WRAPS,
        coverage: 'none',
        packs: [],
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
        recipeId: REC_KOTTFARSSAS,
        coverage: 'none',
        packs: [],
        brokenRules: [
          {
            rule: 'weekdayTime',
            maxMinutes: 30
          }
        ]
      },
      {
        recipeId: REC_FLASKFILE,
        coverage: 'none',
        packs: [],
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

  it('doesn’t flag the recipe gap once the gap has passed (#206)', () => {
    // A two-day gap: Monday’s Fläskfilé can come back on Wednesday.
    const ranked = rankCandidates(
      [
        ...days,
        {
          date: '2026-12-16',
          brokenRules: [],
          swapDates: [],
          dinner: null,
          noSuitableOption: null
        }
      ],
      '2026-12-16',
      {
        recipes: seedRecipes(),
        settings,
        earlier: []
      }
    )
    expect(
      ranked.find((c) => c.recipeId === REC_FLASKFILE)?.brokenRules
    ).toEqual([])
  })

  it('checks a favourite against the favourite gap, before and after (#330)', () => {
    const rulesOf = (date: string, favouriteRecipeGapDays: number) =>
      rankCandidates(
        [
          {
            ...days[1],
            date: '2026-12-13'
          },
          ...days
        ],
        date,
        {
          recipes: seedRecipes().map((r) => ({
            ...r,
            favourite: r.id === REC_FLASKFILE
          })),
          settings: {
            ...settings,
            maxCookingMinutes: DEFAULT_SETTINGS.maxCookingMinutes,
            favouriteRecipeGapDays
          },
          earlier: []
        }
      ).find((c) => c.recipeId === REC_FLASKFILE)?.brokenRules
    for (const date of [
      '2026-12-13',
      '2026-12-15'
    ]) {
      expect(rulesOf(date, 0)).toEqual([])
      expect(rulesOf(date, 7)).toEqual([
        {
          rule: 'recipeGap'
        }
      ])
    }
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
      recipeId: REC_WRAPS,
      coverage: 'none',
      packs: [],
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
      REC_FLASKFILE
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
    expect(listed.map((c) => c.recipeId).sort()).toEqual(
      [
        REC_FLASKFILE,
        REC_KOTTFARSSAS,
        REC_WRAPS
      ].sort()
    )

    const placed = await call(
      `/api/v1/plans/${draft.id}/days/${date}/dinner`,
      'PUT',
      {
        recipeId: REC_WRAPS
      }
    )
    expect(placed.status).toBe(200)
    const day = ((await placed.json()) as Plan).days.find(
      (d) => d.date === date
    )
    expect(day?.dinner).toMatchObject({
      recipeId: REC_WRAPS,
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
        recipeId: REC_ROSTAD_BROCCOLI
      }
    )
    expect(side.status).toBe(422)
    const unknown = await call(`/api/v1/plans/nope/days/${today()}/candidates`)
    expect(unknown.status).toBe(404)
  })
})

describe('the plan mock with freezer packs (#69)', () => {
  const stock: FreezerPack[] = [
    {
      heldAmount: 0,
      id: 'f600',
      ingredientId: ING_FLASKFILE,
      size: 600,
      addedOn: '2026-11-01'
    },
    {
      heldAmount: 0,
      id: 'b140',
      ingredientId: ING_BACON,
      size: 140,
      addedOn: '2026-11-01'
    }
  ]
  const mock = () => {
    const handle = createPlanMockHandler({
      recipes: seedRecipes,
      // Fläskfilé for 4 needs the whole 600 g pack.
      settings: () => ({
        ...settings,
        defaultServings: 4
      }),
      ingredients: () => seedData().ingredients,
      packs: () => stock
    })
    return async <T>(path: string, method = 'GET', body?: unknown) => {
      const response = await handle(
        new Request(`http://localhost${path}`, {
          method,
          body: body === undefined ? undefined : JSON.stringify(body)
        })
      )
      if (!response) throw new Error(`${method} ${path} was not handled`)
      return (await response.json()) as T
    }
  }

  it('gives a pack to one dinner only, and ranks the picker by coverage', async () => {
    const call = mock()
    const draft = await call<Plan>('/api/v1/plans', 'POST', {
      firstDay: today(),
      lastDay: addDays(today(), 1)
    })
    // Fläskfilé on the first day, Köttfärssås (mince and bacon) on the next.
    await call(`/api/v1/plans/${draft.id}/days/${today()}/dinner`, 'PUT', {
      recipeId: REC_FLASKFILE
    })
    await call(
      `/api/v1/plans/${draft.id}/days/${addDays(today(), 1)}/dinner`,
      'PUT',
      {
        recipeId: REC_KOTTFARSSAS
      }
    )
    const { draft: planned } = await call<CurrentPlans>('/api/v1/plans/current')
    expect(
      planned?.days.map((day) => day.dinner?.packs.map((p) => p.packId))
    ).toEqual([
      [
        'f600'
      ],
      [
        'b140'
      ]
    ])

    // On the second day the fläskfilé pack is claimed by the first.
    const second = await call<SlotCandidate[]>(
      `/api/v1/plans/${draft.id}/days/${addDays(today(), 1)}/candidates`
    )
    expect(second.find((c) => c.recipeId === REC_FLASKFILE)?.coverage).toBe(
      'none'
    )
    // On the first day the day's own pack is back in the stock.
    const first = await call<SlotCandidate[]>(
      `/api/v1/plans/${draft.id}/days/${today()}/candidates`
    )
    expect(first.find((c) => c.recipeId === REC_FLASKFILE)).toMatchObject({
      coverage: 'full',
      packs: [
        {
          packId: 'f600',
          amount: 600
        }
      ]
    })
    // Among equally many broken rules, better coverage comes first.
    for (const [a, b] of first.slice(1).map((c, i) => [
      first[i],
      c
    ])) {
      if (a.brokenRules.length === b.brokenRules.length) {
        const rank = {
          full: 0,
          partial: 1,
          none: 2
        }
        expect(rank[a.coverage ?? 'none']).toBeLessThanOrEqual(
          rank[b.coverage ?? 'none']
        )
      }
    }
    // Only recipes whose main protein has an unclaimed pack: the bacon is
    // claimed by the second day.
    const unclaimed = await call<SlotCandidate[]>(
      `/api/v1/plans/${draft.id}/days/${today()}/candidates?protein=unclaimed`
    )
    expect(unclaimed.map((c) => c.recipeId)).toEqual([
      REC_FLASKFILE
    ])
  })
})
