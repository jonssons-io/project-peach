import { describe, expect, it } from 'vitest'
import type { Ingredient } from './api'
import {
  groupIngredients,
  isDuplicateNameConflict,
  sameName,
  thawPhrase,
  thawShort,
  UNCATEGORISED
} from './labels'

function ingredient(name: string, storeCategoryId: string): Ingredient {
  return {
    id: name,
    name,
    storeCategoryId,
    baseUnit: 'g',
    fresh: false,
    canBeFrozen: false,
    freezerMode: null,
    thawDaysAhead: null,
    isProtein: false,
    proteinFamilyId: null
  }
}

const categories = [
  {
    id: 'mejeri',
    name: 'Mejeri'
  },
  {
    id: 'chark',
    name: 'Chark'
  },
  {
    id: 'ost',
    name: 'Ägg och ost'
  }
]

describe('groupIngredients', () => {
  const ingredients = [
    ingredient('Ölkorv', 'chark'),
    ingredient('Bacon', 'chark'),
    ingredient('Grädde', 'mejeri'),
    ingredient('Ägg', 'ost'),
    ingredient('Okänd', 'gone')
  ]

  it('groups by category, both sorted in Swedish order, uncategorised last', () => {
    const groups = groupIngredients(ingredients, categories)
    expect(
      groups.map((g) => [
        g.category,
        g.ingredients.map((i) => i.name)
      ])
    ).toEqual([
      [
        'Chark',
        [
          'Bacon',
          'Ölkorv'
        ]
      ],
      [
        'Mejeri',
        [
          'Grädde'
        ]
      ],
      [
        'Ägg och ost',
        [
          'Ägg'
        ]
      ],
      [
        UNCATEGORISED,
        [
          'Okänd'
        ]
      ]
    ])
  })

  it('keeps empty categories without a search, for dropping into', () => {
    const groups = groupIngredients(
      [
        ingredient('Bacon', 'chark')
      ],
      categories
    )
    expect(
      groups.map((g) => [
        g.categoryId,
        g.ingredients.length
      ])
    ).toEqual([
      [
        'chark',
        1
      ],
      [
        'mejeri',
        0
      ],
      [
        'ost',
        0
      ]
    ])
  })

  it('filters by name, ignoring case, and drops empty categories', () => {
    const groups = groupIngredients(ingredients, categories, '  GRÄ ')
    expect(groups).toEqual([
      {
        categoryId: 'mejeri',
        category: 'Mejeri',
        ingredients: [
          ingredients[2]
        ]
      }
    ])
  })
})

describe('sameName', () => {
  it('ignores case and surrounding spaces but not å, ä, ö', () => {
    expect(sameName(' bacon ', 'Bacon')).toBe(true)
    expect(sameName('Gradde', 'Grädde')).toBe(false)
  })
})

describe('thaw labels', () => {
  it('reads naturally in Swedish', () => {
    expect(thawShort(null)).toBeUndefined()
    expect(thawShort(0)).toBe('Samma dag')
    expect(thawShort(1)).toBe('1 dag innan')
    expect(thawShort(2)).toBe('2 dagar innan')
    expect(thawPhrase(0)).toBe('tina samma dag')
    expect(thawPhrase(3)).toBe('tina 3 dagar innan')
    expect(thawPhrase(null)).toBeUndefined()
  })
})

describe('isDuplicateNameConflict', () => {
  const tortilla: Ingredient = {
    id: '9f0b9b8e-2f5a-4c55-9d43-6c5b0e1f3a21',
    name: 'Tortillabröd',
    storeCategoryId: '36f3b7ed-0809-4d65-806c-a69e3a209cc2',
    baseUnit: 'pieces',
    fresh: false,
    canBeFrozen: true,
    freezerMode: 'loose',
    thawDaysAhead: null,
    isProtein: false,
    proteinFamilyId: null
  }
  const { id: _, ...input } = tortilla

  it('is a duplicate name when creating', () => {
    expect(isDuplicateNameConflict(undefined, input)).toBe(true)
  })

  it('is a duplicate name when an edit keeps the unit and stays freezable', () => {
    expect(
      isDuplicateNameConflict(tortilla, {
        ...input,
        name: 'Tacobröd'
      })
    ).toBe(true)
  })

  it('may be a use of the ingredient when the unit or freezing changes', () => {
    expect(
      isDuplicateNameConflict(tortilla, {
        ...input,
        baseUnit: 'g'
      })
    ).toBe(false)
    expect(
      isDuplicateNameConflict(tortilla, {
        ...input,
        canBeFrozen: false,
        freezerMode: null
      })
    ).toBe(false)
  })
})
