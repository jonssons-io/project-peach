// How a newly placed dinner's extra follows its freezer pack, for the plan mock
// (../mock-api.ts): **Extra servings and packs** in the contract's `Plan`. The
// dinner's own servings never change (#406).
import type { PlanExtra } from '../api'

/** A ready-made meal holds at most this many servings. */
export const MEAL_MAX = 50

const NONE: PlanExtra = {
  use: 'none',
  servings: 0,
  date: null
}

type Settling = {
  /** The dinner's own servings. */
  own: number
  /** The extra as proposed, before the pack. */
  proposed: PlanExtra
  /** The servings of `proposed` that a small pack can't take. */
  needed: number
  /** The first day that could eat a surplus, if any. */
  freeDay: string | undefined
  freezable: boolean
  /** The servings the packs give a dinner this big; null changes nothing. */
  packGives: (servings: number) => number | null
}

/**
 * A leftover-friendly dinner's extra once it has followed the pack. A bigger
 * pack's surplus goes to the extra, else to a leftovers day, else to the
 * freezer, whole or not at all: with nowhere to go nothing changes, and the
 * dinner leaves the pack (#411). A smaller pack's shortfall comes off the extra.
 */
export function settleExtra({
  own,
  proposed,
  needed,
  freeDay,
  freezable,
  packGives
}: Settling): PlanExtra {
  const before = own + proposed.servings
  const pack = packGives(before)
  if (pack === null || pack === before) return proposed
  if (pack < before) {
    const servings = Math.max(needed, proposed.servings - (before - pack))
    return servings > 0
      ? {
          ...proposed,
          servings
        }
      : NONE
  }
  const surplus = pack - before
  const grown: PlanExtra =
    proposed.use !== 'none'
      ? {
          ...proposed,
          servings: proposed.servings + surplus
        }
      : freeDay
        ? {
            use: 'day',
            servings: surplus,
            date: freeDay
          }
        : freezable
          ? {
              use: 'freezer',
              servings: surplus,
              date: null
            }
          : NONE
  return grown.use === 'freezer' && grown.servings > MEAL_MAX ? proposed : grown
}
