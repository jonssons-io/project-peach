// How the plan talks about the freezer packs a dinner uses (#69).
import { formatSize, unknownIngredient } from '@/features/freezer/labels'
import type { Ingredient } from '@/features/ingredients/api'
import { t } from '@/lib/i18n'
import type { FreezerCoverage, PlannedPack } from './api'

export type PackLabelOptions = {
  /**
   * The packs are an active plan's day. One it doesn't hold yet
   * (`deducted` false) is marked "ej uttagen". A draft's and a candidate's
   * packs are never held, so they aren't marked.
   */
  activeDay?: boolean
}

/**
 * One pack: "Nötfärs 500 g", or "Tortillabröd 5 av 8 st" when the dinner
 * takes only part of a loose pack.
 */
export function plannedPackLabel(
  pack: PlannedPack,
  ingredients: Ingredient[] = [],
  { activeDay = false }: PackLabelOptions = {}
): string {
  const ingredient = ingredients.find((i) => i.id === pack.ingredientId)
  const name = ingredient?.name ?? unknownIngredient()
  const label =
    pack.amount < pack.size
      ? t('plan.freezerPacks.partOfPack', {
          name,
          amount: formatSize(pack.amount),
          size: formatSize(pack.size, ingredient)
        })
      : `${name} ${formatSize(pack.size, ingredient)}`
  // A pack of an active day that the plan doesn't hold yet (#277).
  return activeDay && !pack.deducted
    ? t('plan.freezerPacks.notTaken', {
        label
      })
    : label
}

/**
 * The packs as lines, identical ones merged: "2 × Nötfärs 500 g". In the
 * order given.
 */
export function plannedPackLines(
  packs: PlannedPack[],
  ingredients: Ingredient[] = [],
  options: PackLabelOptions = {}
): string[] {
  const counts = new Map<string, number>()
  for (const pack of packs) {
    const label = plannedPackLabel(pack, ingredients, options)
    counts.set(label, (counts.get(label) ?? 0) + 1)
  }
  return [
    ...counts
  ].map(([label, count]) => (count > 1 ? `${count} × ${label}` : label))
}

/** "1 förp. från frysen" */
export function packsSummary(count: number): string {
  return t('plan.freezerPacks.packsSummary', {
    count
  })
}

/** The picker's coverage chip; nothing for no coverage. */
export function coverageLabel(
  coverage: Exclude<FreezerCoverage, 'none'>
): string {
  return t(`plan.freezerPacks.coverage.${coverage}`)
}
