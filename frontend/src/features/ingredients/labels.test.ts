import { describe, expect, it } from 'vitest'
import type { Ingredient } from './api'
import {
  frozenLockedMessage,
  groupIngredients,
  ingredientSaveErrorMessage,
  sameName,
  thawPhrase,
  thawShort,
  UNCATEGORISED,
  unitLockedMessage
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

describe('ingredient save errors', () => {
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
      'Det finns redan en ingrediens som heter Tacobröd. Välj ett annat namn.'
    )
    expect(
      ingredientSaveErrorMessage(conflict('frozenInUse'), tortilla, unfrozen)
    ).toBe(
      'Det ligger förpackningar Tortillabröd i frysen. Ta ut dem ur frysen, eller bocka i Kan frysas igen.'
    )
    expect(
      ingredientSaveErrorMessage(conflict('unitInUse'), tortilla, grams)
    ).toBe(
      'Grundenheten kan inte ändras eftersom recept eller förpackningar i frysen använder Tortillabröd. Behåll styck, eller ta bort Tortillabröd ur dem först.'
    )
  })

  it('works out the cause from the request without a code', () => {
    expect(ingredientSaveErrorMessage(conflict(), undefined, input)).toMatch(
      /^Det finns redan en ingrediens/
    )
    expect(
      ingredientSaveErrorMessage(conflict(), tortilla, {
        ...input,
        name: 'Tacobröd'
      })
    ).toMatch(/^Det finns redan en ingrediens/)
    expect(
      ingredientSaveErrorMessage(conflict(), tortilla, {
        ...unfrozen,
        baseUnit: 'g'
      })
    ).toMatch(/^Det ligger förpackningar/)
    expect(ingredientSaveErrorMessage(conflict(), tortilla, grams)).toMatch(
      /^Grundenheten kan inte ändras/
    )
    expect(
      ingredientSaveErrorMessage(conflict('somethingNew'), tortilla, grams)
    ).toMatch(/^Grundenheten kan inte ändras/)
  })

  it('asks to try again for anything but a 409', () => {
    expect(
      ingredientSaveErrorMessage(
        new TypeError('Failed to fetch'),
        tortilla,
        input
      )
    ).toBe('Det gick inte att spara. Försök igen.')
  })

  it('says before saving what keeps the unit and freezing', () => {
    expect(
      unitLockedMessage(tortilla, {
        recipes: 2,
        packs: 1
      })
    ).toBe(
      'Grundenheten kan inte ändras medan 2 recept och 1 förpackning i frysen använder Tortillabröd. Behåll styck, eller ta bort Tortillabröd ur dem först.'
    )
    expect(
      unitLockedMessage(tortilla, {
        recipes: 0,
        packs: 3
      })
    ).toMatch(/medan 3 förpackningar i frysen använder/)
    expect(
      unitLockedMessage(tortilla, {
        recipes: 0,
        packs: 0
      })
    ).toBeUndefined()
    expect(frozenLockedMessage(tortilla, 1)).toBe(
      'Det ligger 1 förpackning Tortillabröd i frysen. Ta ut den ur frysen innan du bockar ur Kan frysas.'
    )
    expect(frozenLockedMessage(tortilla, 2)).toMatch(
      /2 förpackningar .* Ta ut dem/
    )
    expect(frozenLockedMessage(tortilla, 0)).toBeUndefined()
  })
})
