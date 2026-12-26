import { describe, expect, it } from 'vitest'
import { FAM_FLASK, FAM_NOT } from '@/api/mock-ids'
import type { Ingredient } from '@/features/ingredients/api'
import { seedRecipes } from './mock-api'
import {
  allSpecialTags,
  PLATE_EMOJI,
  pickMainProtein,
  recipeEmoji,
  recipeProtein
} from './protein'

const ingredient = (
  id: string,
  proteinFamilyId: string | null
): Ingredient => ({
  unused: null,
  id,
  name: id,
  storeCategoryId: 'cat',
  baseUnit: 'g',
  fresh: false,
  canBeFrozen: false,
  freezerMode: null,
  thawDaysAhead: null,
  isProtein: proteinFamilyId !== null,
  proteinFamilyId
})

const bacon = ingredient('bacon', FAM_FLASK)
const mince = ingredient('mince', FAM_NOT)
const family = {
  id: FAM_FLASK,
  name: 'Fläsk',
  emoji: '🐷'
}

describe('pickMainProtein', () => {
  it('takes the only protein, whatever is marked', () => {
    expect(
      pickMainProtein(
        [
          bacon
        ],
        null
      )
    ).toBe(bacon)
  })

  it('needs the mark when there are several', () => {
    expect(
      pickMainProtein(
        [
          bacon,
          mince
        ],
        null
      )
    ).toBeUndefined()
    expect(
      pickMainProtein(
        [
          bacon,
          mince
        ],
        'mince'
      )
    ).toBe(mince)
  })
})

describe('recipeEmoji', () => {
  const recipe = {
    ...seedRecipes()[0],
    lines: [
      {
        ingredientId: 'bacon',
        amount: 100
      }
    ]
  }
  const protein = recipeProtein(
    recipe,
    [
      bacon
    ],
    [
      family
    ]
  )

  it('prefers the override, then the family, then a plate', () => {
    expect(recipeEmoji('🍝', protein)).toBe('🍝')
    expect(recipeEmoji(null, protein)).toBe('🐷')
    expect(recipeEmoji(null, undefined)).toBe(PLATE_EMOJI)
  })
})

describe('allSpecialTags', () => {
  it('lists each tag once, case ignored, A–Ö', () => {
    const [a, b] = seedRecipes()
    expect(
      allSpecialTags([
        {
          ...a,
          specialTags: [
            'Ålänning',
            'Fest'
          ]
        },
        {
          ...b,
          specialTags: [
            'fest',
            'Kräftskiva'
          ]
        }
      ])
    ).toEqual([
      'Fest',
      'Kräftskiva',
      'Ålänning'
    ])
  })
})
