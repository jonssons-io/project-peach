import { describe, expect, it } from 'vitest'
import type { PlanSide } from '@/api/generated/types.gen'
import {
  ING_BACON,
  ING_FLASKFILE,
  ING_NOTFARS,
  ING_TORTILLA,
  REC_FLASKFILE,
  REC_KOTTFARSSAS,
  REC_WRAPS
} from '@/api/mock-ids'
import type { FreezerPack } from '@/features/freezer/api'
import { seedData } from '@/features/ingredients/mock-api'
import { seedRecipes } from '@/features/recipes/mock-api'
import type { Plan, PlanDay } from '../api'
import {
  assignPacks,
  coverageOf,
  packServings,
  stockOf
} from './pack-assignment'

const { ingredients } = seedData()
const recipes = seedRecipes()
const recipe = (id: string) => {
  const found = recipes.find((r) => r.id === id)
  if (!found) throw new Error(id)
  return found
}

const pack = (
  id: string,
  ingredientId: string,
  size: number,
  addedOn = '2026-11-01'
): FreezerPack => ({
  heldAmount: 0,
  id,
  ingredientId,
  size,
  addedOn
})

const cooking = (
  date: string,
  recipeId: string,
  servings: number,
  sides: PlanSide[] = []
): PlanDay => ({
  date,
  brokenRules: [],
  swapDates: [],
  noSuitableOption: null,
  dinner: {
    recipeId,
    recipeName: 'Recept',
    servings,
    leftoversOf: null,
    fromFreezer: [],
    packs: [],
    sides,
    extra: null
  }
})

const plan = (days: PlanDay[]): Plan => ({
  id: 'plan-1',
  firstDay: days[0].date,
  lastDay: days[days.length - 1].date,
  status: 'draft',
  keepLaterDinners: true,
  keepHandAddedDinners: true,
  days
})

const options = {
  recipes,
  ingredients,
  today: '2026-12-14',
  tolerance: 20
}

const packIds = (p: Plan) =>
  p.days.map((day) => day.dinner?.packs.map((x) => x.packId) ?? [])

describe('assignPacks (#69 mock)', () => {
  it('takes the closest whole pack, oldest on a tie', () => {
    // Fläskfilé for 4 needs 600 g.
    const [assigned] = assignPacks(
      [
        plan([
          cooking('2026-12-14', REC_FLASKFILE, 4)
        ])
      ],
      stockOf([
        pack('big', ING_FLASKFILE, 900),
        pack('new', ING_FLASKFILE, 550, '2026-12-01'),
        pack('old', ING_FLASKFILE, 650, '2026-10-01')
      ]),
      options
    )
    expect(packIds(assigned)).toEqual([
      [
        'old'
      ]
    ])
  })

  it('takes a pair of whole packs when it comes closer', () => {
    const [assigned] = assignPacks(
      [
        plan([
          cooking('2026-12-14', REC_FLASKFILE, 4)
        ])
      ],
      stockOf([
        pack('a', ING_FLASKFILE, 300),
        pack('b', ING_FLASKFILE, 300),
        pack('c', ING_FLASKFILE, 900)
      ]),
      options
    )
    expect(packIds(assigned)).toEqual([
      [
        'a',
        'b'
      ]
    ])
  })

  it('claims a pack for a side’s scaled amount (#338)', () => {
    const [assigned] = assignPacks(
      [
        plan([
          cooking('2026-12-14', REC_FLASKFILE, 2, [
            {
              kind: 'ingredient',
              ingredientId: ING_BACON,
              always: true,
              amount: 140,
              leftovers: false,
              needsCooking: false,
              canBeLeftovers: false
            }
          ])
        ])
      ],
      stockOf([
        pack('bacon', ING_BACON, 140)
      ]),
      {
        ...options,
        recipes: recipes.map((recipe) =>
          recipe.id === REC_FLASKFILE
            ? {
                ...recipe,
                sides: [
                  {
                    kind: 'ingredient' as const,
                    ingredientId: ING_BACON,
                    always: true,
                    amount: 280
                  }
                ]
              }
            : recipe
        )
      }
    )
    expect(packIds(assigned)).toEqual([
      [
        'bacon'
      ]
    ])
    expect(assigned.days[0].dinner?.packs[0].amount).toBe(140)
  })

  it('gives the largest need first, so a pack goes to one dinner only', () => {
    // Köttfärssås for 12 needs 1 600 g of mince, for 6 only 800 g.
    const [assigned] = assignPacks(
      [
        plan([
          cooking('2026-12-14', REC_KOTTFARSSAS, 6),
          cooking('2026-12-15', REC_KOTTFARSSAS, 12)
        ])
      ],
      stockOf([
        pack('m800', ING_NOTFARS, 800),
        pack('m1600', ING_NOTFARS, 1600)
      ]),
      options
    )
    expect(
      assigned.days.map((day) =>
        day.dinner?.packs
          .filter((p) => p.ingredientId === ING_NOTFARS)
          .map((p) => p.packId)
      )
    ).toEqual([
      [
        'm800'
      ],
      [
        'm1600'
      ]
    ])
  })

  it('empties a loose pack exactly, or the smallest first and tops up', () => {
    // Baconwraps for 2 needs 4 tortillas; for 6, 12.
    const stock = stockOf([
      pack('t8', ING_TORTILLA, 8),
      pack('t4', ING_TORTILLA, 4, '2026-12-01'),
      pack('t5', ING_TORTILLA, 5)
    ])
    const [assigned] = assignPacks(
      [
        plan([
          cooking('2026-12-14', REC_WRAPS, 2),
          cooking('2026-12-15', REC_WRAPS, 6)
        ])
      ],
      stock,
      options
    )
    const tortillas = (day: PlanDay) =>
      day.dinner?.packs
        .filter((p) => p.ingredientId === ING_TORTILLA)
        .map((p) => [
          p.packId,
          p.amount
        ])
    // 12 first: the smallest emptied (4, 5), then 3 of the 8. Then 4:
    // no pack is exactly 4 any more, so 4 of the 5 left in the 8.
    expect(tortillas(assigned.days[1])).toEqual([
      [
        't4',
        4
      ],
      [
        't5',
        5
      ],
      [
        't8',
        3
      ]
    ])
    expect(tortillas(assigned.days[0])).toEqual([
      [
        't8',
        4
      ]
    ])
  })

  it('takes a loose pack that can be emptied exactly', () => {
    const [assigned] = assignPacks(
      [
        plan([
          cooking('2026-12-14', REC_WRAPS, 2)
        ])
      ],
      stockOf([
        pack('t3', ING_TORTILLA, 3),
        pack('t4', ING_TORTILLA, 4),
        pack('t8', ING_TORTILLA, 8)
      ]),
      options
    )
    expect(
      assigned.days[0].dinner?.packs.find(
        (p) => p.ingredientId === ING_TORTILLA
      )
    ).toEqual({
      packId: 't4',
      ingredientId: ING_TORTILLA,
      size: 4,
      amount: 4,
      deducted: false
    })
  })

  it('marks a pack held only in an active plan as deducted (#20)', () => {
    const days = [
      cooking('2026-12-14', REC_FLASKFILE, 4)
    ]
    const [active, draft] = assignPacks(
      [
        {
          ...plan(days),
          status: 'active'
        },
        {
          ...plan(days),
          id: 'draft',
          status: 'draft'
        }
      ],
      stockOf([
        pack('a', ING_FLASKFILE, 600),
        pack('b', ING_FLASKFILE, 600)
      ]),
      options
    )
    expect(active.days[0].dinner?.packs.map((p) => p.deducted)).toEqual([
      true
    ])
    expect(draft.days[0].dinner?.packs.map((p) => p.deducted)).toEqual([
      false
    ])
  })

  it('leaves passed days, leftovers days and freezer days without packs', () => {
    const [assigned] = assignPacks(
      [
        plan([
          cooking('2026-12-13', REC_FLASKFILE, 4),
          cooking('2026-12-14', REC_FLASKFILE, 4)
        ])
      ],
      stockOf([
        pack('a', ING_FLASKFILE, 600),
        pack('b', ING_FLASKFILE, 600)
      ]),
      options
    )
    expect(packIds(assigned)).toEqual([
      [],
      [
        'a'
      ]
    ])
  })
})

describe('a pack that is too big (#411)', () => {
  // Fläskfilé needs 150 g per serving.
  const assigned = (servings: number, sizes: number[], tolerance = 20) =>
    packIds(
      assignPacks(
        [
          plan([
            cooking('2026-12-14', REC_FLASKFILE, servings)
          ])
        ],
        stockOf(sizes.map((size) => pack(String(size), ING_FLASKFILE, size))),
        {
          ...options,
          tolerance
        }
      )[0]
    )[0]

  it('is left, and the closest one that isn’t is taken', () => {
    expect(
      assigned(
        3,
        [
          921
        ]
      )
    ).toEqual([])
    expect(
      assigned(
        3,
        [
          700,
          100
        ]
      )
    ).toEqual([
      '100'
    ])
  })

  it('is taken within the tolerance, or with less than a serving to spare', () => {
    expect(
      assigned(
        6,
        [
          1080
        ]
      )
    ).toEqual([
      '1080'
    ])
    // 23% more than 300 g, and 2.47 servings.
    expect(
      assigned(
        2,
        [
          370
        ]
      )
    ).toEqual([
      '370'
    ])
  })

  it('is kept by a dinner cooked at the servings it gives, at any tolerance', () => {
    const flaskfile = recipe(REC_FLASKFILE)
    const stock = stockOf([
      pack('921', ING_FLASKFILE, 921)
    ])
    const servings = packServings(flaskfile, 3, stock, ingredients, 0)
    expect(servings).toBe(6)
    expect(
      assigned(
        6,
        [
          921
        ],
        0
      )
    ).toEqual([
      '921'
    ])
  })
})

describe('coverageOf (#69 mock)', () => {
  it('is partial for a pack that is short, also within the tolerance (#408), and none for one that is too big', () => {
    const coverage = (size: number) =>
      coverageOf(
        recipe(REC_FLASKFILE),
        3,
        stockOf([
          pack('p', ING_FLASKFILE, size)
        ]),
        ingredients,
        20
      ).coverage
    expect(
      [
        449,
        450,
        540,
        921
      ].map(coverage)
    ).toEqual([
      'partial',
      'full',
      'full',
      'none'
    ])
  })

  it('is full, partial or none from the remaining stock', () => {
    const wraps = recipe(REC_WRAPS)
    expect(
      coverageOf(
        wraps,
        2,
        stockOf([
          pack('t', ING_TORTILLA, 8),
          pack('b', ING_BACON, 140)
        ]),
        ingredients,
        20
      ).coverage
    ).toBe('full')
    expect(
      coverageOf(
        wraps,
        2,
        stockOf([
          pack('t', ING_TORTILLA, 2)
        ]),
        ingredients,
        20
      ).coverage
    ).toBe('partial')
    expect(coverageOf(wraps, 2, [], ingredients, 20)).toEqual({
      coverage: 'none',
      packs: []
    })
  })

  it('does not use the stock up', () => {
    const stock = stockOf([
      pack('a', ING_FLASKFILE, 600)
    ])
    coverageOf(recipe(REC_FLASKFILE), 4, stock, ingredients, 20)
    expect(stock[0].left).toBe(600)
  })
})
