import { describe, expect, it } from 'vitest'
import type { Ingredient } from '@/features/ingredients/api'
import {
  chipLabel,
  formatSize,
  freezableIngredients,
  groupStash,
  sizeChips,
  UNKNOWN_INGREDIENT
} from './labels'

function ingredient(
  id: string,
  name: string,
  overrides: Partial<Ingredient> = {}
): Ingredient {
  return {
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
        id: 'a',
        ingredientId: 'i',
        size: 900,
        addedOn: '2026-12-01'
      },
      {
        id: 'b',
        ingredientId: 'i',
        size: 450,
        addedOn: '2026-11-01'
      },
      {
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
      '2 × 900 g'
    )
    expect(chipLabel(chips[1], ingredient('i', 'I'))).toBe('450 g')
  })
})

describe('formatSize', () => {
  it('adds the base unit', () => {
    expect(formatSize(1500, ingredient('a', 'A')).replace(/\s/g, ' ')).toBe(
      '1 500 g'
    )
    expect(
      formatSize(
        8,
        ingredient('a', 'A', {
          baseUnit: 'pieces'
        })
      )
    ).toBe('8 st')
  })
})

describe('groupStash', () => {
  const ingredients = [
    ingredient('ing-o', 'Ölkorv'),
    ingredient('ing-b', 'Bacon')
  ]

  it('groups A–Ö with totals and the oldest pack first', () => {
    const groups = groupStash(
      [
        {
          ingredientId: 'ing-o',
          packs: [
            {
              id: 'p1',
              ingredientId: 'ing-o',
              size: 300,
              addedOn: '2026-12-01'
            }
          ]
        },
        {
          ingredientId: 'ing-b',
          packs: [
            {
              id: 'p2',
              ingredientId: 'ing-b',
              size: 140,
              addedOn: '2026-12-05'
            },
            {
              id: 'p3',
              ingredientId: 'ing-b',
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
          ingredientId: 'ing-b',
          packs: []
        },
        {
          ingredientId: 'ing-gone',
          packs: [
            {
              id: 'p1',
              ingredientId: 'ing-gone',
              size: 1,
              addedOn: '2026-12-01'
            }
          ]
        }
      ],
      ingredients
    )
    expect(groups.map((g) => g.name)).toEqual([
      UNKNOWN_INGREDIENT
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
