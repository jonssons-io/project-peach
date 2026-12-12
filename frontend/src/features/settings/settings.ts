import { queryOptions } from '@tanstack/react-query'
import { getSettings, updateSettings } from '@/api/generated/sdk.gen'
import type {
  HouseholdSettings,
  HouseholdSettingsInput,
  Weekday
} from '@/api/generated/types.gen'

export type {
  HouseholdSettings,
  HouseholdSettingsInput,
  Weekday
} from '@/api/generated/types.gen'

export const WEEKDAYS = [
  'monday',
  'tuesday',
  'wednesday',
  'thursday',
  'friday',
  'saturday',
  'sunday'
] as const satisfies readonly Weekday[]

export const WEEKDAY_LABELS: Record<Weekday, string> = {
  monday: 'Måndag',
  tuesday: 'Tisdag',
  wednesday: 'Onsdag',
  thursday: 'Torsdag',
  friday: 'Fredag',
  saturday: 'Lördag',
  sunday: 'Söndag'
}

/** What `getSettings` returns for a household that has never saved any. */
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

/** Reads the household's settings, or the defaults if none are saved. */
export async function fetchSettings(): Promise<HouseholdSettings> {
  const { data } = await getSettings({
    throwOnError: true
  })
  return data
}

/**
 * Saves the household's whole settings and returns them as saved. A
 * `HouseholdSettings` can be sent as it is: the backend ignores the dinner
 * calendar's read-only fields.
 */
export async function saveSettings(
  settings: HouseholdSettingsInput
): Promise<HouseholdSettings> {
  const { data } = await updateSettings({
    body: settings,
    throwOnError: true
  })
  return data
}

/**
 * The household is in the key, although the request doesn't carry it (the
 * backend reads it from the token), so switching household refetches.
 */
export function settingsQueryKey(householdId: string) {
  return [
    'settings',
    householdId
  ] as const
}

export function settingsQueryOptions(householdId: string) {
  return queryOptions({
    queryKey: settingsQueryKey(householdId),
    queryFn: fetchSettings
  })
}
