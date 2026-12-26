import { describe, expect, it } from 'vitest'
import { tk } from '@/test/tk'
import type { PreferredSide, Recipe } from './api'
import { seedRecipes } from './mock-api'
import {
  unusedIngredientFinder,
  unusedIngredientText,
  unusedSides
} from './usage'

const line = (ingredientId: string) => ({
  ingredientId,
  amount: 100
})

const recipe = (
  id: string,
  ingredientIds: string[],
  rest: Partial<Recipe> = {}
): Recipe => ({
  ...seedRecipes()[0],
  id,
  name: id,
  isSide: false,
  sides: [],
  lines: ingredientIds.map(line),
  ...rest
})

const side = (id: string, ingredientIds: string[]) =>
  recipe(id, ingredientIds, {
    isSide: true
  })

const recipeSide = (recipeId: string): PreferredSide => ({
  kind: 'recipe',
  recipeId,
  always: false,
  servings: null
})

const ingredientSide = (ingredientId: string): PreferredSide => ({
  kind: 'ingredient',
  ingredientId,
  always: true,
  amount: 100
})

describe('unusedSides', () => {
  it('finds the sides no main has, A–Ö', () => {
    const recipes = [
      side('Ärtmos', []),
      side('Coleslaw', []),
      side('Mos', []),
      recipe('Korv', [], {
        sides: [
          recipeSide('Mos')
        ]
      })
    ]
    expect(unusedSides(recipes).map((r) => r.id)).toEqual([
      'Coleslaw',
      'Ärtmos'
    ])
  })
})

describe('unusedIngredientFinder', () => {
  const recipes = [
    recipe(
      'Korv',
      [
        'korv'
      ],
      {
        sides: [
          recipeSide('Mos'),
          ingredientSide('broccoli')
        ]
      }
    ),
    side('Mos', [
      'potatis'
    ]),
    side('Potatissallad', [
      'potatis',
      'majonnäs'
    ]),
    side('Coleslaw', [
      'majonnäs'
    ])
  ]
  const find = unusedIngredientFinder(recipes)

  it('counts a main’s lines, its plain sides and its side recipes’ lines', () => {
    expect(find('korv')).toBeUndefined()
    expect(find('broccoli')).toBeUndefined()
    // In an unused side too, but Mos is enough.
    expect(find('potatis')).toBeUndefined()
  })

  it('finds an ingredient no recipe has', () => {
    const unused = find('lax')
    expect(unused).toEqual({
      sides: []
    })
    expect(unused && unusedIngredientText(unused)).toBe(
      tk('recipes.unused.ingredient')
    )
  })

  it('names the unused sides that have the ingredient', () => {
    const unused = find('majonnäs')
    expect(unused && unusedIngredientText(unused)).toBe(
      tk('recipes.unused.ingredientInSides', {
        sides: 'Coleslaw, Potatissallad'
      })
    )
  })

  it('stops warning when a main gets the side, and warns again without it', () => {
    const withSide = recipes.map((r) =>
      r.id === 'Korv'
        ? {
            ...r,
            sides: [
              ...r.sides,
              recipeSide('Coleslaw')
            ]
          }
        : r
    )
    expect(unusedIngredientFinder(withSide)('majonnäs')).toBeUndefined()
    expect(unusedIngredientFinder(recipes)('majonnäs')).toBeDefined()
  })
})
