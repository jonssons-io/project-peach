// A simple stand-in for the backend's freezer-aware planner (#68, live), used
// only by the plan mock (../mock-api.ts) when VITE_MOCK_API=true.
//
// It follows **Freezer packs** in the contract's `Plan` (#408, #411): a dinner
// never takes a pack that is too big for it, and coverage counts only what it
// takes. Where the rest of a bigger pack goes is in settle-extra.ts. One
// simplification: packs are assigned on every read and never stored, so a day
// doesn't keep a pack that became too big after its time to thaw.
import type { FreezerPack } from '@/features/freezer/api'
import type { Ingredient } from '@/features/ingredients/api'
import type { Recipe } from '@/features/recipes/api'
import { scaleAmount } from '@/features/recipes/scale'
import type { FreezerCoverage, Plan, PlannedPack } from '../api'
import { madeLines } from './made-lines'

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
  /** Rounded up to a whole base unit. */
  amount: number
  /** Before it was rounded up. */
  exact: number
  /** The servings the dinner is cooked at. */
  servings: number
}

/** The servings that `total` of the ingredient gives, rounded. */
const gives = (need: Omit<Need, 'key'>, total: number) =>
  Math.floor((total * need.servings) / need.exact + 0.5 + 1e-9)

/** Whether packs of this total differ from the need by at most `tolerance` %. */
const withinTolerance = (
  need: Omit<Need, 'key'>,
  total: number,
  tolerance: number
) => Math.abs(total - need.amount) * 100 <= tolerance * need.amount

/**
 * Whether whole packs of this total stay in the freezer (#411): they are
 * bigger than the need beyond the tolerance, and give at least one serving
 * more than the dinner is cooked at.
 */
const tooBig = (need: Omit<Need, 'key'>, total: number, tolerance: number) =>
  total > need.amount &&
  !withinTolerance(need, total, tolerance) &&
  gives(need, total) > need.servings

/**
 * The freezable ingredients of a dinner's lines. An ingredient on several of
 * them is one need, rounded up once.
 */
function needsOf(
  lines: ReturnType<typeof madeLines>,
  servings: number,
  ingredients: Ingredient[]
): Omit<Need, 'key'>[] {
  const amounts = new Map<string, number>()
  for (const { ingredientId, amount } of lines) {
    // A plain side from before amounts (#338) claims nothing.
    if (amount === null) continue
    amounts.set(ingredientId, (amounts.get(ingredientId) ?? 0) + amount)
  }
  return [
    ...amounts
  ].flatMap(([ingredientId, amount]) => {
    const ingredient = ingredients.find((i) => i.id === ingredientId)
    if (!ingredient?.canBeFrozen || !ingredient.freezerMode || amount <= 0) {
      return []
    }
    return [
      {
        ingredient,
        // Less a hair, so 6.67 servings of a side doesn't round 500 g to 501.
        amount: Math.max(1, Math.ceil(amount - 1e-6)),
        exact: amount,
        servings
      }
    ]
  })
}

/** The freezable ingredients of a recipe's own lines, the largest need first. */
const recipeNeeds = (
  recipe: Recipe,
  servings: number,
  ingredients: Ingredient[]
) =>
  needsOf(
    recipe.lines.map((line) => ({
      ingredientId: line.ingredientId,
      amount: scaleAmount(line.amount, recipe.servings, servings)
    })),
    servings,
    ingredients
  ).sort((a, b) => b.amount - a.amount)

/** A copy, for taking packs without using the stock up. */
const copyOf = (stock: Stock): Stock =>
  stock.map((pack) => ({
    ...pack
  }))

const available = (stock: Stock, ingredientId: string) =>
  stock.filter((p) => p.ingredientId === ingredientId && p.left > 0)

/**
 * Takes the packs for one need from the stock, and returns what it took.
 * Whole pack: the closest pack or pair of packs (oldest on a tie) that isn't
 * too big; with a null `tolerance` none is. Loose: a pack that can be emptied exactly, otherwise the smallest packs are
 * emptied first and the last one is topped up from.
 */
function take(
  stock: Stock,
  need: Omit<Need, 'key'>,
  tolerance: number | null
): PlannedPack[] {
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
      if (tolerance !== null && tooBig(need, total, tolerance)) return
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
  /** The household's `packTolerancePercent`. */
  tolerance: number
}

/**
 * Assigns packs to what every day of the plans makes, in order, from the
 * stock (which it uses up). Within a plan, the largest needs go first, and
 * on a tie the earlier day. Returns the plans with each dinner's packs.
 */
export function assignPacks<P extends Plan>(
  plans: P[],
  stock: Stock,
  { recipes, ingredients, today, tolerance }: Assignable
): P[] {
  return plans.map((plan) => {
    const needs: Need[] = []
    for (const day of plan.days) {
      const dinner = day.dinner
      if (!dinner || day.date < today) continue
      const recipe = recipes.find((r) => r.id === dinner.recipeId)
      if (!recipe) continue
      for (const need of needsOf(
        madeLines(dinner, recipe, recipes),
        dinner.servings,
        ingredients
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
        ...take(stock, need, tolerance)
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
 * packs it would take. Full: they cover all it needs of every freezable
 * ingredient (#408). Partial: they cover something. None: nothing, or the
 * recipe has no freezable ingredient.
 */
export function coverageOf(
  recipe: Recipe,
  servings: number,
  stock: Stock,
  ingredients: Ingredient[],
  tolerance: number
): {
  coverage: FreezerCoverage
  packs: PlannedPack[]
} {
  const copy = copyOf(stock)
  const needs = recipeNeeds(recipe, servings, ingredients)
  let covered = 0
  const packs: PlannedPack[] = []
  for (const need of needs) {
    const taken = take(copy, need, tolerance)
    packs.push(...taken)
    const total = taken.reduce((sum, p) => sum + p.amount, 0)
    if (total >= need.amount) covered++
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

/**
 * The servings the packs give a recipe cooked at `servings`, or null when they
 * change nothing (**Extra servings and packs** in `Plan`): the whole-pack
 * ingredient with the largest need gets its closest pack or pair, whatever its
 * size, and that differs from the need beyond the tolerance.
 */
export function packServings(
  recipe: Recipe,
  servings: number,
  stock: Stock,
  ingredients: Ingredient[],
  tolerance: number
): number | null {
  const copy = copyOf(stock)
  for (const need of recipeNeeds(recipe, servings, ingredients)) {
    if (need.ingredient.freezerMode !== 'wholePack') continue
    const taken = take(copy, need, null)
    if (taken.length === 0) continue
    const total = taken.reduce((sum, pack) => sum + pack.size, 0)
    return withinTolerance(need, total, tolerance)
      ? null
      : Math.max(1, gives(need, total))
  }
  return null
}

/** Takes a newly placed dinner's packs from the stock, which it uses up. */
export function claimPacks(
  recipe: Recipe,
  servings: number,
  stock: Stock,
  ingredients: Ingredient[],
  tolerance: number
): void {
  for (const need of recipeNeeds(recipe, servings, ingredients)) {
    take(stock, need, tolerance)
  }
}

/** Ranks coverage for sorting: full first. */
export const COVERAGE_RANK: Record<FreezerCoverage, number> = {
  full: 0,
  partial: 1,
  none: 2
}
