import { describe, expect, it } from 'vitest'
import {
  ING_B,
  ING_GONE,
  ING_O,
  REC_A,
  REC_B,
  REC_EMPTY,
  REC_GONE
} from '@/api/mock-ids'
import type { Ingredient } from '@/features/ingredients/api'
import { unitShort } from '@/features/ingredients/labels'
import type { Recipe } from '@/features/recipes/api'
import { tk } from '@/test/tk'
import {
  chipLabel,
  formatServings,
  formatSize,
  freezableIngredients,
  freezableRecipes,
  groupMeals,
  groupStash,
  sizeChips,
  unknownIngredient,
  unknownRecipe
} from './labels'

function ingredient(
  id: string,
  name: string,
  overrides: Partial<Ingredient> = {}
): Ingredient {
  return {
    unused: null,
    id,
    name,
    storeCategoryId: 'cat',
    baseUnit: 'g',
    fresh: false,
    canBeFrozen: true,
    freezerMode: 'wholePack',
    thawDaysAhead: 1,
    isProtein: false,
    proteinFamilyId: null,
    ...overrides
  }
}

describe('sizeChips', () => {
  it('merges packs of the same size, largest first, oldest pack first', () => {
    const chips = sizeChips([
      {
        heldAmount: 0,
        id: 'a',
        ingredientId: 'i',
        size: 900,
        addedOn: '2026-12-01'
      },
      {
        heldAmount: 0,
        id: 'b',
        ingredientId: 'i',
        size: 450,
        addedOn: '2026-11-01'
      },
      {
        heldAmount: 0,
        id: 'c',
        ingredientId: 'i',
        size: 900,
        addedOn: '2026-10-01'
      }
    ])
    expect(chips.map((c) => c.size)).toEqual([
      900,
      450
    ])
    expect(chips[0].packs.map((p) => p.id)).toEqual([
      'c',
      'a'
    ])
    expect(chipLabel(chips[0], ingredient('i', 'I')).replace(/\s/g, ' ')).toBe(
      `2 × 900 ${unitShort('g')}`
    )
    expect(chipLabel(chips[1], ingredient('i', 'I'))).toBe(
      `450 ${unitShort('g')}`
    )
  })
})

describe('sizeChips with a plan holding packs (#277)', () => {
  it('keeps a pack the plan holds part of apart from one it does not', () => {
    const chips = sizeChips([
      {
        id: 'a',
        ingredientId: 'i',
        size: 300,
        addedOn: '2026-12-01',
        heldAmount: 0
      },
      {
        id: 'b',
        ingredientId: 'i',
        size: 300,
        addedOn: '2026-11-01',
        heldAmount: 200
      }
    ])
    expect(
      chips.map((c) => [
        c.size,
        c.heldAmount
      ])
    ).toEqual([
      [
        300,
        0
      ],
      [
        300,
        200
      ]
    ])
    expect(chips.map((c) => c.packs.map((p) => p.id))).toEqual([
      [
        'a'
      ],
      [
        'b'
      ]
    ])
  })
})

describe('formatSize', () => {
  it('adds the base unit', () => {
    expect(formatSize(1500, ingredient('a', 'A')).replace(/\s/g, ' ')).toBe(
      `1 500 ${unitShort('g')}`
    )
    expect(
      formatSize(
        8,
        ingredient('a', 'A', {
          baseUnit: 'pieces'
        })
      )
    ).toBe(`8 ${unitShort('pieces')}`)
  })
})

describe('groupStash', () => {
  const ingredients = [
    ingredient(ING_O, 'Ölkorv'),
    ingredient(ING_B, 'Bacon')
  ]

  it('groups A–Ö with totals and the oldest pack first', () => {
    const groups = groupStash(
      [
        {
          unused: null,
          ingredientId: ING_O,
          packs: [
            {
              heldAmount: 0,
              id: 'p1',
              ingredientId: ING_O,
              size: 300,
              addedOn: '2026-12-01'
            }
          ]
        },
        {
          unused: null,
          ingredientId: ING_B,
          packs: [
            {
              heldAmount: 0,
              id: 'p2',
              ingredientId: ING_B,
              size: 140,
              addedOn: '2026-12-05'
            },
            {
              heldAmount: 0,
              id: 'p3',
              ingredientId: ING_B,
              size: 200,
              addedOn: '2026-11-01'
            }
          ]
        }
      ],
      ingredients
    )
    expect(groups.map((g) => g.name)).toEqual([
      'Bacon',
      'Ölkorv'
    ])
    expect(groups[0].total).toBe(340)
    expect(groups[0].packs.map((p) => p.id)).toEqual([
      'p3',
      'p2'
    ])
  })

  it('skips empty groups and names unknown ingredients', () => {
    const groups = groupStash(
      [
        {
          unused: null,
          ingredientId: ING_B,
          packs: []
        },
        {
          unused: null,
          ingredientId: ING_GONE,
          packs: [
            {
              heldAmount: 0,
              id: 'p1',
              ingredientId: ING_GONE,
              size: 1,
              addedOn: '2026-12-01'
            }
          ]
        }
      ],
      ingredients
    )
    expect(groups.map((g) => g.name)).toEqual([
      unknownIngredient()
    ])
  })
})

describe('freezableIngredients', () => {
  it('keeps only ingredients that can be frozen, A–Ö', () => {
    expect(
      freezableIngredients([
        ingredient('c', 'Tortilla'),
        ingredient('a', 'Grädde', {
          canBeFrozen: false
        }),
        ingredient('b', 'Bacon')
      ]).map((i) => i.name)
    ).toEqual([
      'Bacon',
      'Tortilla'
    ])
  })
})

describe('ready-made meals', () => {
  const meal = (id: string, servings: number, addedOn: string) => ({
    id,
    recipeId: REC_A,
    servings,
    addedOn,
    plannedFor: null,
    plannedFrom: null
  })

  it('says portion or portioner', () => {
    expect(formatServings(1)).toBe(
      tk('freezer.servings', {
        count: 1
      })
    )
    expect(formatServings(6)).toBe(
      tk('freezer.servings', {
        count: 6
      })
    )
  })

  it('groups meals per recipe A–Ö, with totals and unknown recipes', () => {
    const recipe = (id: string, name: string, freezable = true): Recipe => ({
      unused: false,
      id,
      name,
      servings: 4,
      cookingMinutes: 30,
      lines: [],
      instructions: null,
      sourceUrl: null,
      leftoverFriendly: false,
      freezable,
      isSide: false,
      favourite: false,
      sides: [],
      specialTags: [],
      mainProteinIngredientId: null,
      emoji: null
    })
    const groups = groupMeals(
      [
        {
          recipeId: REC_B,
          meals: [
            meal('x', 2, '2026-11-02'),
            meal('y', 4, '2026-11-01')
          ]
        },
        {
          recipeId: REC_A,
          meals: [
            meal('z', 3, '2026-11-01')
          ]
        },
        {
          recipeId: REC_GONE,
          meals: [
            meal('w', 1, '2026-11-01')
          ]
        },
        {
          recipeId: REC_EMPTY,
          meals: []
        }
      ],
      [
        recipe(REC_A, 'Ärtsoppa'),
        recipe(REC_B, 'Köttfärssås')
      ]
    )
    expect(
      groups.map((g) => [
        g.name,
        g.total
      ])
    ).toEqual([
      // The key sorts where "freezer…" does; the Swedish text sorts under O.
      [
        tk('freezer.unknownRecipe'),
        1
      ],
      [
        'Köttfärssås',
        6
      ],
      [
        'Ärtsoppa',
        3
      ]
    ])
    expect(groups[1].meals.map((m) => m.id)).toEqual([
      'y',
      'x'
    ])
    expect(
      freezableRecipes([
        recipe('1', 'Ärtsoppa'),
        recipe('2', 'Wraps', false),
        recipe('3', 'Biff')
      ]).map((r) => r.name)
    ).toEqual([
      'Biff',
      'Ärtsoppa'
    ])
    expect(unknownRecipe()).toBe(tk('freezer.unknownRecipe'))
  })
})
