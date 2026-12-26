import { describe, expect, it } from 'vitest'
import type { PreferredSide, Recipe } from './api'
import { seedRecipes } from './mock-api'
import { unusedIngredient, unusedSides } from './unused-mock'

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

describe('unusedIngredient', () => {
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

  it('is null for a main’s lines, its plain sides and its side recipes’ lines', () => {
    expect(unusedIngredient(recipes, 'korv')).toBeNull()
    expect(unusedIngredient(recipes, 'broccoli')).toBeNull()
    // In an unused side too, but Mos is enough.
    expect(unusedIngredient(recipes, 'potatis')).toBeNull()
  })

  it('has no sides when no recipe has the ingredient', () => {
    expect(unusedIngredient(recipes, 'lax')).toEqual({
      sides: []
    })
  })

  it('names the unused sides that have the ingredient, A–Ö', () => {
    expect(unusedIngredient(recipes, 'majonnäs')).toEqual({
      sides: [
        {
          recipeId: 'Coleslaw',
          name: 'Coleslaw'
        },
        {
          recipeId: 'Potatissallad',
          name: 'Potatissallad'
        }
      ]
    })
  })
})
