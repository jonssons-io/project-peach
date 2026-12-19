// A stand-in for the backend's plan length suggestion (#74), used only by
// the plan mock (../mock-api.ts) when VITE_MOCK_API=true. It follows the
// contract's `PlanLengthSuggestion`: quantities only, no rules.
// TODO(#174): delete with the plan mock.
import type { PlanLengthSuggestion } from '@/api/generated/types.gen'
import type { Ingredient } from '@/features/ingredients/api'
import type { Recipe } from '@/features/recipes/api'
import { pickMainProtein, proteinIngredients } from '@/features/recipes/protein'
import { MAX_PLAN_DAYS } from '../api'
import type { Stock } from './pack-assignment'

function median(values: number[]): number {
  const sorted = [
    ...values
  ].sort((a, b) => a - b)
  const middle = Math.floor(sorted.length / 2)
  return sorted.length % 2 === 1
    ? sorted[middle]
    : (sorted[middle - 1] + sorted[middle]) / 2
}

type Suggestable = {
  recipes: Recipe[]
  ingredients: Ingredient[]
  /** The freezer's packs, less what the active plan has claimed. */
  stock: Stock
  defaultServings: number
}

/**
 * How many dinners the protein left in the stock covers. One dinner of a
 * protein needs the default servings times the median amount per serving
 * of the main recipes that have it as their main protein.
 */
export function suggestPlanLength({
  recipes,
  ingredients,
  stock,
  defaultServings
}: Suggestable): PlanLengthSuggestion {
  // Each protein's amount per serving, one entry per main recipe.
  const perServing = new Map<string, number[]>()
  for (const recipe of recipes) {
    if (recipe.isSide || recipe.servings <= 0) continue
    const main = pickMainProtein(
      proteinIngredients(
        recipe.lines.map((line) => line.ingredientId),
        ingredients
      ),
      recipe.mainProteinIngredientId
    )
    if (!main) continue
    const amount = recipe.lines
      .filter((line) => line.ingredientId === main.id)
      .reduce((sum, line) => sum + line.amount, 0)
    if (amount <= 0) continue
    perServing.set(main.id, [
      ...(perServing.get(main.id) ?? []),
      amount / recipe.servings
    ])
  }

  let freezerDinners = 0
  for (const [ingredientId, amounts] of perServing) {
    const left = stock
      .filter((pack) => pack.ingredientId === ingredientId)
      .reduce((sum, pack) => sum + pack.left, 0)
    freezerDinners += Math.floor(left / (median(amounts) * defaultServings))
  }
  return {
    freezerDinners,
    days: freezerDinners > 0 ? Math.min(freezerDinners, MAX_PLAN_DAYS) : null
  }
}
