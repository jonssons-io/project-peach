import { describe, expect, it } from 'vitest'
import { tk } from '@/test/tk'
import type { Ingredient } from './api'
import {
  frozenLockedMessage,
  groupIngredients,
  ingredientSaveErrorMessage,
  sameName,
  thawPhrase,
  thawShort,
  uncategorised,
  unitLockedMessage
} from './labels'

function ingredient(name: string, storeCategoryId: string): Ingredient {
  return {
    unused: null,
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
        uncategorised(),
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
    expect(thawShort(0)).toBe(tk('ingredients.thaw.short.sameDay'))
    expect(thawShort(1)).toBe(
      tk('ingredients.thaw.short.daysBefore', {
        count: 1
      })
    )
    expect(thawShort(2)).toBe(
      tk('ingredients.thaw.short.daysBefore', {
        count: 2
      })
    )
    expect(thawPhrase(0)).toBe(tk('ingredients.thaw.phrase.sameDay'))
    expect(thawPhrase(3)).toBe(
      tk('ingredients.thaw.phrase.daysBefore', {
        count: 3
      })
    )
    expect(thawPhrase(null)).toBeUndefined()
  })
})

describe('ingredient save errors', () => {
  const tortilla: Ingredient = {
    unused: null,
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
  const conflict = (code?: string) => ({
    status: 409,
    title: 'Conflict',
    code
  })
  const unfrozen = {
    ...input,
    canBeFrozen: false,
    freezerMode: null
  }
  const grams = {
    ...input,
    baseUnit: 'g' as const
  }

  it('names each 409 cause from its code', () => {
    expect(
      ingredientSaveErrorMessage(conflict('duplicateName'), tortilla, {
        ...unfrozen,
        name: 'Tacobröd'
      })
    ).toBe(
      tk('ingredients.errors.duplicateIngredient', {
        name: 'Tacobröd'
      })
    )
    expect(
      ingredientSaveErrorMessage(conflict('frozenInUse'), tortilla, unfrozen)
    ).toBe(
      tk('ingredients.errors.frozenInUse', {
        name: 'Tortillabröd'
      })
    )
    expect(
      ingredientSaveErrorMessage(conflict('unitInUse'), tortilla, grams)
    ).toBe(
      tk('ingredients.errors.unitInUse', {
        name: 'Tortillabröd',
        unit: tk('ingredients.units.pieces.inSentence')
      })
    )
  })

  it('works out the cause from the request without a code', () => {
    expect(ingredientSaveErrorMessage(conflict(), undefined, input)).toMatch(
      /^ingredients\.errors\.duplicateIngredient /
    )
    expect(
      ingredientSaveErrorMessage(conflict(), tortilla, {
        ...input,
        name: 'Tacobröd'
      })
    ).toMatch(/^ingredients\.errors\.duplicateIngredient /)
    expect(
      ingredientSaveErrorMessage(conflict(), tortilla, {
        ...unfrozen,
        baseUnit: 'g'
      })
    ).toMatch(/^ingredients\.errors\.frozenInUse /)
    expect(ingredientSaveErrorMessage(conflict(), tortilla, grams)).toMatch(
      /^ingredients\.errors\.unitInUse /
    )
    expect(
      ingredientSaveErrorMessage(conflict('somethingNew'), tortilla, grams)
    ).toMatch(/^ingredients\.errors\.unitInUse /)
  })

  it('says an ingredient is perishable or freezable, not both', () => {
    expect(
      ingredientSaveErrorMessage(
        {
          status: 422,
          title: 'Unprocessable Entity',
          code: 'freshAndFreezable'
        },
        tortilla,
        {
          ...input,
          fresh: true
        }
      )
    ).toBe(tk('ingredients.errors.freshAndFreezable'))
  })

  it('asks to try again for anything else', () => {
    expect(
      ingredientSaveErrorMessage(
        {
          status: 422,
          title: 'Unprocessable Entity'
        },
        tortilla,
        input
      )
    ).toBe(tk('ingredients.errors.saveFailed'))
  })

  it('says there is no connection when the request never arrives (#354)', () => {
    expect(
      ingredientSaveErrorMessage(
        new TypeError('Failed to fetch'),
        tortilla,
        input
      )
    ).toBe(tk('offline.notSaved'))
  })

  it('says before saving what keeps the unit and freezing', () => {
    expect(
      unitLockedMessage(tortilla, {
        recipes: 2,
        packs: 1
      })
    ).toBe(
      tk('ingredients.unitLocked.message', {
        uses: tk('ingredients.unitLocked.both', {
          recipes: tk('ingredients.unitLocked.recipes', {
            count: 2
          }),
          packs: tk('ingredients.unitLocked.packs', {
            count: 1
          })
        }),
        name: 'Tortillabröd',
        unit: tk('ingredients.units.pieces.inSentence')
      })
    )
    expect(
      unitLockedMessage(tortilla, {
        recipes: 0,
        packs: 3
      })
    ).toBe(
      tk('ingredients.unitLocked.message', {
        uses: tk('ingredients.unitLocked.packs', {
          count: 3
        }),
        name: 'Tortillabröd',
        unit: tk('ingredients.units.pieces.inSentence')
      })
    )
    expect(
      unitLockedMessage(tortilla, {
        recipes: 0,
        packs: 0
      })
    ).toBeUndefined()
    expect(frozenLockedMessage(tortilla, 1)).toBe(
      tk('ingredients.frozenLocked', {
        count: 1,
        name: 'Tortillabröd'
      })
    )
    expect(frozenLockedMessage(tortilla, 2)).toBe(
      tk('ingredients.frozenLocked', {
        count: 2,
        name: 'Tortillabröd'
      })
    )
    expect(frozenLockedMessage(tortilla, 0)).toBeUndefined()
  })
})
