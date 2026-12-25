// A simple stand-in for the backend's freezer-aware planner (#68, live), used
// only by the plan mock (../mock-api.ts) when VITE_MOCK_API=true.
//
// It follows the product rules in AFFiNE Decisions (Freezer and planning
// 5, 7, 8) closely enough to show the UI, with two simplifications: the
// servings never change to fit a pack beyond the pack tolerance, and extra
// servings from an oversized pack go nowhere.
import type { FreezerPack } from '@/features/freezer/api'
import type { Ingredient } from '@/features/ingredients/api'
import type { Recipe, SideRef } from '@/features/recipes/api'
import { scaleAmount } from '@/features/recipes/scale'
import { sideLines } from '@/features/recipes/sides'
import type { FreezerCoverage, Plan, PlannedPack } from '../api'

/**
 * A pack and how much of it is still unclaimed. `size` is the pack as it was
 * added, before what the active plan holds (the backend's
 * `FreezerPack.size + heldAmount`), so the stock here is the whole pack.
 */
type StockPack = FreezerPack & {
  left: number
}

/** The freezer as the planner sees it: what each pack still has. */
export type Stock = StockPack[]

export function stockOf(packs: FreezerPack[]): Stock {
  return packs
    .map((pack) => ({
      ...pack,
      left: pack.size
    }))
    .sort((a, b) => a.addedOn.localeCompare(b.addedOn))
}

/** One freezable ingredient a dinner needs, in its base unit. */
type Need = {
  key: string
  ingredient: Ingredient
  amount: number
}

/**
 * The freezable ingredients of a recipe and its sides at the given servings.
 * An ingredient in several of them is one need, rounded up once.
 */
function needsOf(
  recipe: Recipe,
  servings: number,
  ingredients: Ingredient[],
  sides: SideRef[] = [],
  recipes: Recipe[] = []
): Omit<Need, 'key'>[] {
  const amounts = new Map<string, number>()
  const add = (ingredientId: string, amount: number) =>
    amounts.set(ingredientId, (amounts.get(ingredientId) ?? 0) + amount)
  for (const line of recipe.lines) {
    add(line.ingredientId, scaleAmount(line.amount, recipe.servings, servings))
  }
  for (const side of sides) {
    for (const line of sideLines(side, recipe, servings, recipes)) {
      // A plain side from before amounts (#338) claims nothing.
      if (line.amount !== null) add(line.ingredientId, line.amount)
    }
  }
  return [
    ...amounts
  ].flatMap(([ingredientId, amount]) => {
    const ingredient = ingredients.find((i) => i.id === ingredientId)
    if (!ingredient?.canBeFrozen || !ingredient.freezerMode) return []
    return [
      {
        ingredient,
        // Less a hair, so 6.67 servings of a side doesn't round 500 g to 501.
        amount: Math.ceil(amount - 1e-6)
      }
    ]
  })
}

const available = (stock: Stock, ingredientId: string) =>
  stock.filter((p) => p.ingredientId === ingredientId && p.left > 0)

/**
 * Takes the packs for one need from the stock, and returns what it took.
 * Whole pack: the closest pack or pair of packs (oldest on a tie). Loose:
 * a pack that can be emptied exactly, otherwise the smallest packs are
 * emptied first and the last one is topped up from.
 */
function take(stock: Stock, need: Omit<Need, 'key'>): PlannedPack[] {
  const packs = available(stock, need.ingredient.id)
  if (packs.length === 0) return []
  const claim = (pack: StockPack, amount: number): PlannedPack => {
    pack.left -= amount
    return {
      packId: pack.id,
      ingredientId: pack.ingredientId,
      size: pack.size,
      amount,
      deducted: false
    }
  }

  if (need.ingredient.freezerMode === 'wholePack') {
    // Only untouched packs are thawed whole.
    const whole = packs.filter((p) => p.left === p.size)
    let best: StockPack[] = []
    let bestDiff = Number.POSITIVE_INFINITY
    const consider = (choice: StockPack[]) => {
      const total = choice.reduce((sum, p) => sum + p.size, 0)
      const diff = Math.abs(total - need.amount)
      if (diff < bestDiff) {
        best = choice
        bestDiff = diff
      }
    }
    // Singles first, so a single wins a tie with a pair; oldest first.
    for (const pack of whole) {
      consider([
        pack
      ])
    }
    whole.forEach((a, i) => {
      for (const b of whole.slice(i + 1)) {
        consider([
          a,
          b
        ])
      }
    })
    return best.map((pack) => claim(pack, pack.size))
  }

  const exact = packs.find((p) => p.left === need.amount)
  if (exact)
    return [
      claim(exact, need.amount)
    ]
  const taken: PlannedPack[] = []
  let rest = need.amount
  for (const pack of [
    ...packs
  ].sort((a, b) => a.left - b.left)) {
    if (rest <= 0) break
    const amount = Math.min(pack.left, rest)
    taken.push(claim(pack, amount))
    rest -= amount
  }
  return taken
}

type Assignable = {
  recipes: Recipe[]
  ingredients: Ingredient[]
  /** From today on; packs aren't assigned to days that have passed. */
  today: string
}

/**
 * Assigns packs to every cooking day of the plans, in order, from the
 * stock (which it uses up). Within a plan, the largest needs go first, and
 * on a tie the earlier day. Returns the plans with each dinner's packs.
 */
export function assignPacks<P extends Plan>(
  plans: P[],
  stock: Stock,
  { recipes, ingredients, today }: Assignable
): P[] {
  return plans.map((plan) => {
    const needs: Need[] = []
    for (const day of plan.days) {
      const dinner = day.dinner
      if (
        !dinner ||
        dinner.leftoversOf ||
        dinner.fromFreezer.length > 0 ||
        day.date < today
      )
        continue
      const recipe = recipes.find((r) => r.id === dinner.recipeId)
      if (!recipe) continue
      for (const need of needsOf(
        recipe,
        dinner.servings,
        ingredients,
        dinner.sides,
        recipes
      )) {
        needs.push({
          ...need,
          key: day.date
        })
      }
    }
    needs.sort((a, b) => b.amount - a.amount || a.key.localeCompare(b.key))
    const byDate = new Map<string, PlannedPack[]>()
    for (const need of needs) {
      byDate.set(need.key, [
        ...(byDate.get(need.key) ?? []),
        ...take(stock, need)
      ])
    }
    return {
      ...plan,
      days: plan.days.map((day) =>
        day.dinner
          ? {
              ...day,
              dinner: {
                ...day.dinner,
                // The active plan holds its packs (#20); a draft's are only
                // claimed.
                packs: (byDate.get(day.date) ?? []).map((pack) => ({
                  ...pack,
                  deducted: plan.status === 'active'
                }))
              }
            }
          : day
      )
    }
  })
}

/**
 * How well the remaining stock covers a recipe at the servings, and the
 * packs it would take. Full: every freezable ingredient is covered. Partial:
 * some are, at least in part. None: none, or the recipe has none.
 */
export function coverageOf(
  recipe: Recipe,
  servings: number,
  stock: Stock,
  ingredients: Ingredient[]
): {
  coverage: FreezerCoverage
  packs: PlannedPack[]
} {
  // Work on a copy, so a candidate doesn't use the stock up.
  const copy = stock.map((pack) => ({
    ...pack
  }))
  const needs = needsOf(recipe, servings, ingredients).sort(
    (a, b) => b.amount - a.amount
  )
  let covered = 0
  const packs: PlannedPack[] = []
  for (const need of needs) {
    const taken = take(copy, need)
    packs.push(...taken)
    const total = taken.reduce((sum, p) => sum + p.amount, 0)
    // A whole pack covers the need whatever its size: the dinner follows it.
    if (
      taken.length > 0 &&
      (need.ingredient.freezerMode === 'wholePack' || total >= need.amount)
    ) {
      covered++
    }
  }
  return {
    coverage:
      needs.length > 0 && covered === needs.length
        ? 'full'
        : packs.length > 0
          ? 'partial'
          : 'none',
    packs
  }
}

/** Ranks coverage for sorting: full first. */
export const COVERAGE_RANK: Record<FreezerCoverage, number> = {
  full: 0,
  partial: 1,
  none: 2
}
