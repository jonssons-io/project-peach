// Days without cooking (#342, "Bara värma"): what needs cooking, and what a
// day with a `noCooking` event can have. The rules are the contract's, "Days
// without cooking" in `Plan`; the plan screen and the mock both ask here.
import { type Recipe, type SideRef, sideKey } from '@/features/recipes/api'
import type { PlanEvent } from './events-api'

/** Whether one of a day's own events says that nothing is cooked. */
export const hasNoCooking = (events: readonly PlanEvent[]): boolean =>
  events.some((e) => e.kind === 'noCooking')

/**
 * Whether a day with these events can eat a cooking day's extra servings
 * without a leftovers event: one without events, or a day without cooking,
 * whose event only says what can be made there.
 */
export const mayEatExtra = (events: readonly PlanEvent[]): boolean =>
  events.length === 0 ||
  (hasNoCooking(events) &&
    events.every((e) => e.kind === 'noCooking' || e.kind === 'moreServings'))

/**
 * Whether making the side takes cooking: a side recipe with a cooking time.
 * A plain ingredient has none.
 */
export const sideNeedsCooking = (side: SideRef, recipes: Recipe[]): boolean =>
  side.kind === 'recipe' &&
  recipes.some(
    (r) => r.id === side.recipeId && r.isSide && r.cookingMinutes > 0
  )

/**
 * Whether a day without cooking can make these sides of the recipe. None may
 * need cooking, except a varied one when the recipe has another that doesn't,
 * which the day then gets instead.
 */
export function sidesWithoutCooking(
  recipe: Recipe,
  made: readonly SideRef[],
  recipes: Recipe[]
): boolean {
  const keys = new Set(made.map(sideKey))
  const cooked = recipe.sides.filter(
    (side) => keys.has(sideKey(side)) && sideNeedsCooking(side, recipes)
  )
  return (
    cooked.every((side) => !side.always) &&
    (cooked.length === 0 ||
      recipe.sides.some(
        (side) => !side.always && !sideNeedsCooking(side, recipes)
      ))
  )
}

/**
 * Whether a day without cooking can have the recipe as its own dinner.
 * `sides` are the ones it arrives with, by default all the recipe has.
 */
export const canHaveWithoutCooking = (
  recipe: Recipe,
  recipes: Recipe[],
  sides: readonly SideRef[] = recipe.sides
): boolean =>
  recipe.cookingMinutes === 0 && sidesWithoutCooking(recipe, sides, recipes)
