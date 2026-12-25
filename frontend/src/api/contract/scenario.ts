// A contract scenario (#310): requests and the answers the contract says
// they get, written once and run against both adapters. `vitest run` runs
// the scenarios against the mock; `npm run test:contract` runs the same
// files against the backend (vitest.contract.config.ts).
import { describe, it } from 'vitest'
import {
  backendTarget,
  type Household,
  mockTarget,
  type Target
} from './targets'

export type { Answer, Household } from './targets'

const target: Target =
  process.env.CONTRACT_TARGET === 'backend' ? backendTarget : mockTarget

/** A group of scenarios about one behaviour of the contract. */
export function behaviour(name: string, scenarios: () => void): void {
  describe(`${name} (${target.name})`, scenarios)
}

/**
 * Scenarios the mock can't answer yet, run against the backend only. `until`
 * is the ticket that teaches the mock and changes this to `behaviour`.
 */
export function backendBehaviour(
  name: string,
  until: string,
  scenarios: () => void
): void {
  if (target === backendTarget) behaviour(name, scenarios)
  else describe.skip(`${name} (the mock learns it in ${until})`, scenarios)
}

/** One scenario, in a household of its own. */
export function scenario(
  name: string,
  run: (household: Household) => Promise<void>
): void {
  it(name, async () => run(await target.household()))
}

/** The day `days` after `day` (YYYY-MM-DD). */
export function plusDays(day: string, days: number): string {
  const date = new Date(`${day}T12:00:00Z`)
  date.setUTCDate(date.getUTCDate() + days)
  return date.toISOString().slice(0, 10)
}

/** The weekday of a day, as the settings name it. */
export function weekdayOf(day: string): string {
  return [
    'sunday',
    'monday',
    'tuesday',
    'wednesday',
    'thursday',
    'friday',
    'saturday'
  ][new Date(`${day}T12:00:00Z`).getUTCDay()]
}
