import { describe, expect, it } from 'vitest'
import type { FreezerPack } from '@/features/freezer/api'
import type { Ingredient } from '@/features/ingredients/api'
import type { Recipe } from '@/features/recipes/api'
import { suggestPlanLength } from './length-suggestion-mock'
import { stockOf } from './pack-assignment'

const ingredient = (id: string, isProtein: boolean) =>
  ({
    id,
    name: id,
    isProtein
  }) as Ingredient

const recipe = (
  id: string,
  lines: [
    string,
    number
  ][],
  servings = 4,
  isSide = false
) =>
  ({
    id,
    name: id,
    servings,
    isSide,
    mainProteinIngredientId: null,
    lines: lines.map(([ingredientId, amount]) => ({
      ingredientId,
      amount
    }))
  }) as Recipe

const packs = (ingredientId: string, ...sizes: number[]): FreezerPack[] =>
  sizes.map((size, index) => ({
    heldAmount: 0,
    id: `${ingredientId}-${index}`,
    ingredientId,
    size,
    addedOn: '2026-12-01'
  }))

const ingredients = [
  ingredient('tenderloin', true),
  ingredient('mince', true),
  ingredient('rice', false)
]

describe('suggestPlanLength', () => {
  it("follows the contract's example: the median need per dinner", () => {
    // 150 g and 200 g per serving: 175 g, so 700 g a dinner at 4 servings.
    expect(
      suggestPlanLength({
        recipes: [
          recipe('a', [
            [
              'tenderloin',
              600
            ]
          ]),
          recipe(
            'b',
            [
              [
                'tenderloin',
                400
              ]
            ],
            2
          )
        ],
        ingredients,
        stock: stockOf(packs('tenderloin', 800, 800, 800)),
        defaultServings: 4
      })
    ).toEqual({
      freezerDinners: 3,
      days: 3
    })
  })

  it('counts only proteins that a main recipe has as its main protein', () => {
    const suggestion = suggestPlanLength({
      recipes: [
        // A side's protein and a main's rice say nothing about a dinner.
        recipe(
          'side',
          [
            [
              'mince',
              400
            ]
          ],
          4,
          true
        ),
        recipe('main', [
          [
            'rice',
            300
          ]
        ])
      ],
      ingredients,
      stock: stockOf([
        ...packs('mince', 2000),
        ...packs('rice', 2000)
      ]),
      defaultServings: 4
    })
    expect(suggestion).toEqual({
      freezerDinners: 0,
      days: null
    })
  })

  it('suggests at most the longest plan, and only what is left in a pack', () => {
    const recipes = [
      recipe('a', [
        [
          'mince',
          400
        ]
      ])
    ]
    expect(
      suggestPlanLength({
        recipes,
        ingredients,
        stock: stockOf(packs('mince', 20000)),
        defaultServings: 4
      })
    ).toEqual({
      freezerDinners: 50,
      days: 42
    })

    const stock = stockOf(packs('mince', 1000))
    stock[0].left = 400
    expect(
      suggestPlanLength({
        recipes,
        ingredients,
        stock,
        defaultServings: 4
      }).freezerDinners
    ).toBe(1)
  })
})
