// What a planned day makes, for the mocks' shopping lists and freezer packs.
import type { Recipe } from '@/features/recipes/api'
import { scaleAmount } from '@/features/recipes/scale'
import { sameSide, sideLines, sideQuantity } from '@/features/recipes/sides'
import type { PlanDinner } from '../api'

/**
 * The lines a day's dinner needs (#341), not rounded: a cooking day's recipe
 * at its servings and all its sides, and on a day that eats leftovers or
 * ready-made meals only the sides it makes itself. An ingredient side without
 * an amount has a null one.
 */
export function madeLines(
  dinner: PlanDinner,
  recipe: Recipe,
  recipes: Recipe[]
): {
  ingredientId: string
  amount: number | null
}[] {
  const cooks = !dinner.leftoversOf && dinner.fromFreezer.length === 0
  return [
    ...(cooks
      ? recipe.lines.map((line) => ({
          ingredientId: line.ingredientId,
          amount: scaleAmount(line.amount, recipe.servings, dinner.servings)
        }))
      : []),
    ...dinner.sides
      .filter((side) => !side.leftovers)
      .flatMap((side) => {
        // The main's servings the side is made for, which are whole. Worked
        // back from the answered amount, as that is rounded to 4 decimals.
        const answered = side.kind === 'recipe' ? side.servings : side.amount
        const preferred = recipe.sides.find((s) => sameSide(s, side))
        const perServing = preferred && sideQuantity(preferred, recipe, 1)
        const servings =
          answered !== null && perServing
            ? Math.round(answered / perServing)
            : dinner.servings
        return sideLines(side, recipe, servings, recipes)
      })
  ]
}
