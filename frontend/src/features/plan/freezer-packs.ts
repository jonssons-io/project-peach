// How the plan talks about the freezer packs a dinner uses (#69).
import { formatSize, UNKNOWN_INGREDIENT } from '@/features/freezer/labels'
import type { Ingredient } from '@/features/ingredients/api'
import type { FreezerCoverage, PlannedPack } from './api'

/**
 * One pack: "Nötfärs 500 g", or "Tortillabröd 5 av 8 st" when the dinner
 * takes only part of a loose pack.
 */
export function plannedPackLabel(
  pack: PlannedPack,
  ingredients: Ingredient[] = []
): string {
  const ingredient = ingredients.find((i) => i.id === pack.ingredientId)
  const name = ingredient?.name ?? UNKNOWN_INGREDIENT
  return pack.amount < pack.size
    ? `${name} ${formatSize(pack.amount)} av ${formatSize(pack.size, ingredient)}`
    : `${name} ${formatSize(pack.size, ingredient)}`
}

/**
 * The packs as lines, identical ones merged: "2 × Nötfärs 500 g". In the
 * order given.
 */
export function plannedPackLines(
  packs: PlannedPack[],
  ingredients: Ingredient[] = []
): string[] {
  const counts = new Map<string, number>()
  for (const pack of packs) {
    const label = plannedPackLabel(pack, ingredients)
    counts.set(label, (counts.get(label) ?? 0) + 1)
  }
  return [
    ...counts
  ].map(([label, count]) => (count > 1 ? `${count} × ${label}` : label))
}

/** "1 förp. från frysen" */
export function packsSummary(count: number): string {
  return `${count} förp. från frysen`
}

/** The picker's coverage chip; nothing for no coverage. */
export const COVERAGE_LABELS: Record<
  Exclude<FreezerCoverage, 'none'>,
  string
> = {
  full: 'Allt i frysen',
  partial: 'Delvis i frysen'
}
