// Whether a day keeps its dinner when its events change (#373, #379). Part of
// the plan mock (../mock-api.ts), following "When an event changes" in the
// contract's `Plan`: only a dinner that the change makes stop fitting is
// planned again.
import { type Recipe, sideKey } from '@/features/recipes/api'
import { sameTag } from '@/features/recipes/protein'
import { sideMinutes } from '@/features/recipes/sides'
import type { HouseholdSettings } from '@/features/settings/settings'
import { WEEKDAYS } from '@/features/settings/settings'
import { weekdayIndex } from '../dates'
import type { PlanEvent } from '../events-api'
import { hasNoCooking } from '../no-cooking'
import { type DaySide, type KeptSide, keptWithin } from './day-sides'

/** What a day's events and weekday ask of its dinner. */
export type DayRules = {
  /** The longest anything made that day may take, 0 without cooking, or null. */
  limit: number | null
  noCooking: boolean
  /** The special day's tag. */
  tag?: string
  servings: number
}

/** The rules of `date` with its own `events`. */
export function dayRules(
  date: string,
  events: readonly PlanEvent[],
  settings: HouseholdSettings
): DayRules {
  const rules: DayRules = {
    limit: settings.maxCookingMinutes[WEEKDAYS[weekdayIndex(date)]] ?? null,
    noCooking: hasNoCooking(events),
    servings: settings.defaultServings
  }
  for (const event of events) {
    if (event.kind === 'limitedTime') rules.limit = event.maxMinutes
    if (event.kind === 'special') rules.tag = event.tag
    if (event.kind === 'moreServings') rules.servings = event.servings
  }
  if (rules.noCooking) rules.limit = 0
  return rules
}

const suits = (recipe: Recipe, { tag }: DayRules) =>
  tag === undefined
    ? recipe.specialTags.length === 0
    : recipe.specialTags.some((own) => sameTag(own, tag))

/**
 * The sides of a dinner that stays when its day's rules go from `before` to
 * `after`, or undefined when it has to be planned again: it breaks the day's
 * time limit, special tag or rule about cooking, and didn't before. A shorter
 * limit counts also when the dinner was over the old one. A varied side that
 * alone stops fitting is swapped for one that does. The gaps never count.
 */
export function keptDinner(
  recipe: Recipe,
  had: KeptSide,
  before: DayRules,
  after: DayRules,
  recipes: Recipe[]
): KeptSide | undefined {
  const source = had.source ?? 'cooking'
  // Leftovers of a special recipe suit an ordinary day; the planner gives them
  // to one.
  const fine =
    suits(recipe, after) || (source === 'leftovers' && after.tag === undefined)
  // Breaking a special day's rule before doesn't excuse an ordinary day's.
  const dayTypeChanged =
    (before.tag === undefined) !== (after.tag === undefined)
  if (!fine && (suits(recipe, before) || dayTypeChanged)) return undefined

  const { limit } = after
  if (limit === null) return had
  const minutes = source === 'cooking' ? recipe.cookingMinutes : 0
  const onRecipe = new Set(recipe.sides.map(sideKey))
  const fits = (sides: readonly DaySide[]) =>
    minutes <= limit &&
    sides.every(
      (side) =>
        side.leftovers ||
        !onRecipe.has(sideKey(side)) ||
        sideMinutes(side, recipes) <= limit
    )
  if (fits(had.sides)) return had
  // It was too slow before too, and the rule isn't stricter now.
  if (
    before.noCooking ||
    (!after.noCooking && before.limit !== null && limit >= before.limit)
  ) {
    return had
  }
  const kept = keptWithin(had, limit, recipes)
  return fits(kept.sides) ? kept : undefined
}
