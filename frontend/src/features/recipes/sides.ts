import type { PlanSide } from '@/api/generated/types.gen'
import {
  type PreferredSide,
  type Recipe,
  type RecipeInput,
  type SideRef,
  sideKey
} from './api'
import { scaleAmount } from './scale'

/** Only what tells which side it is, the way a plan day's sides are sent. */
export function sideRef(side: SideRef): SideRef {
  return side.kind === 'ingredient'
    ? {
        kind: 'ingredient',
        ingredientId: side.ingredientId
      }
    : {
        kind: 'recipe',
        recipeId: side.recipeId
      }
}

/** Whether two sides are the same ingredient or recipe. */
export const sameSide = (a: SideRef, b: SideRef): boolean =>
  sideKey(a) === sideKey(b)

/** Whether a recipe with this side can be saved as it is (#346). */
export const canBeSaved = (
  side: PreferredSide
): side is PreferredSide & RecipeInput['sides'][number] =>
  side.kind === 'recipe' || side.amount !== null

/**
 * The sides saved before plain ingredients had an amount (#338). The recipe
 * can't be saved again until they have one.
 */
export const sidesWithoutAmount = (
  recipe: Pick<Recipe, 'sides'>
): PreferredSide[] => recipe.sides.filter((side) => !canBeSaved(side))

/** How long a side takes to make. A plain ingredient has no time. */
export const sideMinutes = (side: SideRef, recipes: Recipe[]): number =>
  side.kind === 'recipe'
    ? (recipes.find((r) => r.id === side.recipeId)?.cookingMinutes ?? 0)
    : 0

/**
 * How long a main and its sides take (#362). They are cooked at the same time,
 * so it is the longest of their times, never the sum.
 */
export const longestMinutes = (
  main: Pick<Recipe, 'cookingMinutes'>,
  sides: readonly SideRef[],
  recipes: Recipe[]
): number =>
  Math.max(
    main.cookingMinutes,
    ...sides.map((side) => sideMinutes(side, recipes))
  )

/**
 * How much of a side goes with `servings` of its main (#338): servings of a
 * side recipe, or an amount of an ingredient. Null for an ingredient saved
 * before sides had amounts. Not rounded: that's done once, when it's shown.
 */
export function sideQuantity(
  side: PreferredSide,
  main: Pick<Recipe, 'servings'>,
  servings: number
): number | null {
  const own =
    side.kind === 'recipe' ? (side.servings ?? main.servings) : side.amount
  return own === null ? null : scaleAmount(own, main.servings, servings)
}

/**
 * A side as a planned dinner answers it (#337): what `servings` of the main
 * make of it, rounded to 4 decimals, whether the day has to cook it (#413) and
 * whether it eats it as leftovers (#341). Only the mocks work it out; the app
 * shows what the backend sends. Whether it can be leftovers (#430) depends on
 * the plan, so the plan mock says that on every answer.
 */
export function planSide(
  side: PreferredSide,
  main: Pick<Recipe, 'servings'>,
  servings: number,
  needsCooking: boolean,
  leftovers = false
): PlanSide {
  const quantity = sideQuantity(side, main, servings)
  const rounded = quantity === null ? null : Number(quantity.toFixed(4))
  return side.kind === 'ingredient'
    ? {
        kind: 'ingredient',
        ingredientId: side.ingredientId,
        always: side.always,
        amount: rounded,
        leftovers,
        needsCooking,
        canBeLeftovers: false
      }
    : {
        kind: 'recipe',
        recipeId: side.recipeId,
        always: side.always,
        servings: rounded ?? servings,
        leftovers,
        needsCooking,
        canBeLeftovers: false
      }
}

/**
 * The ingredients one of the main's sides needs with `servings` of the main,
 * not rounded. None for a side the main no longer has.
 */
export function sideLines(
  ref: SideRef,
  main: Pick<Recipe, 'servings' | 'sides'>,
  servings: number,
  recipes: Recipe[]
): {
  ingredientId: string
  amount: number | null
}[] {
  const side = main.sides.find((s) => sameSide(s, ref))
  if (!side) return []
  const quantity = sideQuantity(side, main, servings)
  if (side.kind === 'ingredient') {
    return [
      {
        ingredientId: side.ingredientId,
        amount: quantity
      }
    ]
  }
  const recipe = recipes.find((r) => r.id === side.recipeId)
  if (!recipe || quantity === null) return []
  return recipe.lines.map((line) => ({
    ingredientId: line.ingredientId,
    amount: scaleAmount(line.amount, recipe.servings, quantity)
  }))
}
