import { describe, expect, it } from 'vitest'
import { ING_BROCCOLI, ING_GRADDE, REC_ROSTAD_BROCCOLI } from '@/api/mock-ids'
import type { PreferredSide } from './api'
import { seedRecipes } from './mock-api'
import { planSide, sideLines, sideQuantity } from './sides'

const coleslaw = (servings: number | null): PreferredSide => ({
  kind: 'recipe',
  recipeId: REC_ROSTAD_BROCCOLI,
  always: true,
  servings
})
const broccoli = (amount: number | null): PreferredSide => ({
  kind: 'ingredient',
  ingredientId: ING_BROCCOLI,
  always: true,
  amount
})
const main = (servings: number) => ({
  servings
})

describe('a side with its main (#338)', () => {
  it('scales its own servings with the dinner’s', () => {
    expect(sideQuantity(coleslaw(5), main(3), 6)).toBe(10)
    // Without its own, it is made for as many as the main.
    expect(sideQuantity(coleslaw(null), main(3), 6)).toBe(6)
  })

  it('scales an ingredient’s amount, and has none for an old side', () => {
    expect(sideQuantity(broccoli(400), main(4), 2)).toBe(200)
    expect(sideQuantity(broccoli(null), main(4), 2)).toBeNull()
  })

  it('needs the side recipe’s ingredients for its servings, unrounded', () => {
    const side = {
      ...seedRecipes()[3],
      servings: 4,
      lines: [
        {
          ingredientId: ING_GRADDE,
          amount: 100
        }
      ]
    }
    // 5 × 4 ÷ 3 servings of a side made for 4.
    const recipe = {
      ...main(3),
      sides: [
        coleslaw(5)
      ]
    }
    const [line] = sideLines(coleslaw(5), recipe, 4, [
      side
    ])
    expect(line.ingredientId).toBe(ING_GRADDE)
    expect(line.amount).toBeCloseTo(166.667, 2)
    // A side the main no longer has needs nothing.
    expect(
      sideLines(broccoli(400), recipe, 4, [
        side
      ])
    ).toEqual([])
  })

  it('is answered with what the day makes of it, to 4 decimals (#337)', () => {
    expect(planSide(coleslaw(5), main(3), 4, true)).toEqual({
      ...coleslaw(5),
      servings: 6.6667,
      leftovers: false,
      needsCooking: true,
      canBeLeftovers: false
    })
    expect(planSide(broccoli(null), main(4), 2, false, true)).toEqual({
      ...broccoli(null),
      leftovers: true,
      needsCooking: false,
      canBeLeftovers: false
    })
  })
})
