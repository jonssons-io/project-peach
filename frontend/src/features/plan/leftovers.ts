// Leftover days (#71): where a dinner's extra servings go, and which days
// can eat them.
import type { PlanDay } from './api'
import { addDays } from './dates'
import { decidingEvent } from './day-kind'
import type { PlanEvent } from './events-api'
import { mayEatExtra } from './no-cooking'

/**
 * How many days after cooking leftovers can be eaten, kept in the fridge.
 * A Rester condition's source day must be at most this many days before
 * it (#71). A setting later, if needed.
 */
export const FRIDGE_DAYS = 2

/**
 * The days that can eat a cooking day's leftovers (#71): the next
 * FRIDGE_DAYS days that are in the plan, from today on, have no condition
 * (Bara värma is fine, #342) and don't eat another day's leftovers. The day
 * that already eats them stays a choice whatever conditions it got since
 * (#379). A day that cooks gets the leftovers instead of its dinner, but not
 * one that other days eat from: the contract refuses it (422).
 */
export function leftoversDaysFor(
  days: PlanDay[],
  date: string,
  events: PlanEvent[],
  today: string
): PlanDay[] {
  const window = Array.from(
    {
      length: FRIDGE_DAYS
    },
    (_, index) => addDays(date, index + 1)
  )
  const canEat = (day: PlanDay) => {
    const own = events.filter((e) => e.date === day.date)
    return (
      mayEatExtra(own) ||
      (day.dinner?.leftoversOf === date && !decidingEvent(own))
    )
  }
  return days.filter(
    (day) =>
      window.includes(day.date) &&
      day.date >= today &&
      canEat(day) &&
      (!day.dinner?.leftoversOf || day.dinner.leftoversOf === date) &&
      !day.dinner?.fromFreezer.length &&
      !days.some((other) => other.dinner?.leftoversOf === day.date)
  )
}
