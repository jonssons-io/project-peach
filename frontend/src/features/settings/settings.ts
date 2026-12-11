import { queryOptions } from '@tanstack/react-query'
import type { DinnerCalendar } from '@/features/calendar/api'

/*
 * TODO(#42): provisional. The settings endpoints aren't in
 * backend/openapi/peach.yaml yet, so these types and the mocked
 * fetchSettings/saveSettings stand in for the generated client. When #42's
 * contract merges, replace them with the generated `HouseholdSettings` type
 * and `getSettingsOptions` / `updateSettingsMutation`, and delete the mock.
 *
 * The shape assumed here (camelCase, as the contract's naming rules say):
 *   GET /api/v1/settings  -> HouseholdSettings
 *   PUT /api/v1/settings  HouseholdSettings -> HouseholdSettings (422 on invalid)
 *
 * `dinnerCalendar` is assumed from #83 (see features/calendar/api.ts): its
 * `calendarName` and `connectedByUserId` are read-only, filled in by the
 * backend (TODO(#82)).
 */

export const WEEKDAYS = [
  'monday',
  'tuesday',
  'wednesday',
  'thursday',
  'friday',
  'saturday',
  'sunday'
] as const

export type Weekday = (typeof WEEKDAYS)[number]

export const WEEKDAY_LABELS: Record<Weekday, string> = {
  monday: 'Måndag',
  tuesday: 'Tisdag',
  wednesday: 'Onsdag',
  thursday: 'Torsdag',
  friday: 'Fredag',
  saturday: 'Lördag',
  sunday: 'Söndag'
}

export type HouseholdSettings = {
  /** Longest cooking time per weekday in minutes; `null` means no limit. */
  maxCookingMinutes: Record<Weekday, number | null>
  /** Days before the same exact protein (bacon) may come back. */
  proteinGapDays: number
  /** Days before the same protein family (pork) may come back. */
  proteinFamilyGapDays: number
  /** Days before the same recipe may come back. */
  recipeGapDays: number
  /** The big shop: the last of this weekday before a plan starts. */
  bigShoppingDay: Weekday
  /** The weekly shop for perishables. */
  weeklyShoppingDay: Weekday
  /** Plan the next day as leftovers when a recipe is leftover friendly. */
  alwaysMakeLeftovers: boolean
  /** How far a whole pack may differ from the need before servings change. */
  packTolerancePercent: number
  /** Servings for a normal dinner. */
  defaultServings: number
  /** The Google calendar dinners are written to; `null` means no sync. */
  dinnerCalendar: DinnerCalendar | null
}

export const DEFAULT_SETTINGS: HouseholdSettings = {
  maxCookingMinutes: {
    monday: null,
    tuesday: null,
    wednesday: null,
    thursday: null,
    friday: null,
    saturday: null,
    sunday: null
  },
  proteinGapDays: 7,
  proteinFamilyGapDays: 2,
  recipeGapDays: 14,
  bigShoppingDay: 'saturday',
  weeklyShoppingDay: 'saturday',
  alwaysMakeLeftovers: false,
  packTolerancePercent: 20,
  defaultServings: 4,
  dinnerCalendar: null
}

/** Allowed ranges, checked by the form (and, later, by the backend). */
export const LIMITS = {
  cookingMinutes: {
    min: 1,
    max: 600
  },
  gapDays: {
    min: 0,
    max: 365
  },
  packTolerancePercent: {
    min: 0,
    max: 100
  },
  defaultServings: {
    min: 1,
    max: 20
  }
} as const

// --- Mock backend (TODO(#42): delete) ---------------------------------------

const MOCK_STORAGE_PREFIX = 'peach.mock.settings.'
const MOCK_DELAY_MS = 300

function delay() {
  return new Promise((resolve) => setTimeout(resolve, MOCK_DELAY_MS))
}

/** Reads the household's settings, or the defaults if none are saved. */
export async function fetchSettings(
  householdId: string
): Promise<HouseholdSettings> {
  await delay()
  try {
    const stored = localStorage.getItem(MOCK_STORAGE_PREFIX + householdId)
    if (stored) {
      return {
        ...DEFAULT_SETTINGS,
        ...(JSON.parse(stored) as Partial<HouseholdSettings>)
      }
    }
  } catch {
    // Fall through to the defaults.
  }
  return DEFAULT_SETTINGS
}

/** Saves the household's settings and returns them as stored. */
export async function saveSettings(
  householdId: string,
  settings: HouseholdSettings
): Promise<HouseholdSettings> {
  await delay()
  localStorage.setItem(
    MOCK_STORAGE_PREFIX + householdId,
    JSON.stringify(settings)
  )
  return settings
}

// ---------------------------------------------------------------------------

export function settingsQueryKey(householdId: string) {
  return [
    'settings',
    householdId
  ] as const
}

export function settingsQueryOptions(householdId: string) {
  return queryOptions({
    queryKey: settingsQueryKey(householdId),
    queryFn: () => fetchSettings(householdId)
  })
}
