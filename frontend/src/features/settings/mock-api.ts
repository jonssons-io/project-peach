// An in-memory stand-in for GET and PUT /api/v1/settings until the backend
// (#42) serves them. TODO(#42): delete once the backend is live. It is loaded
// only when VITE_MOCK_API=true (see src/api/mocks.ts).
//
// The settings are kept in localStorage, so they survive a reload. The mock
// can't see the household (the backend reads it from the token), so every
// household shares them.
import {
  DEFAULT_SETTINGS,
  type HouseholdSettings
} from '@/features/settings/settings'

const STORAGE_KEY = 'peach.mock.settings'
/**
 * Try the calendar problem banner by setting this in localStorage to
 * `reconnect`, `calendarUnavailable` or any other text (an unknown value):
 * the saved dinner calendar then answers with that `problem`, until the
 * settings are saved again (the backend clears it then).
 */
const PROBLEM_KEY = 'peach.mock.calendarProblem'

/** The saved settings, or the defaults. The plan and shopping mocks read them too. */
export function readMockSettings(): HouseholdSettings {
  try {
    const stored = localStorage.getItem(STORAGE_KEY)
    if (stored) {
      const settings = {
        ...DEFAULT_SETTINGS,
        ...(JSON.parse(stored) as Partial<HouseholdSettings>)
      }
      const problem = localStorage.getItem(PROBLEM_KEY)
      if (problem && settings.dinnerCalendar) {
        return {
          ...settings,
          dinnerCalendar: {
            ...settings.dinnerCalendar,
            problem: problem as NonNullable<
              HouseholdSettings['dinnerCalendar']
            >['problem']
          }
        }
      }
      return settings
    }
  } catch {
    // Fall through to the defaults.
  }
  return DEFAULT_SETTINGS
}

/**
 * The settings as the contract answers them: `favouriteRecipeGapDays` is
 * always there. TODO(#328): drop this once the settings have it (#330).
 */
const answer = (settings: HouseholdSettings) => ({
  favouriteRecipeGapDays: 14,
  ...settings
})

export function createSettingsMockHandler() {
  return async (request: Request): Promise<Response | undefined> => {
    const { pathname } = new URL(request.url)
    if (pathname !== '/api/v1/settings') return undefined
    const method = request.method.toUpperCase()
    if (method === 'GET') return Response.json(answer(readMockSettings()))
    if (method !== 'PUT') return undefined
    // The form sends the dinner calendar's read-only fields as well, so they
    // are stored as they come, much as the backend would fill them in.
    const body = (await request.json()) as HouseholdSettings
    // Saving a calendar checks it again, which clears a problem.
    const settings: HouseholdSettings = {
      ...body,
      dinnerCalendar: body.dinnerCalendar && {
        ...body.dinnerCalendar,
        problem: null
      }
    }
    localStorage.removeItem(PROBLEM_KEY)
    localStorage.setItem(STORAGE_KEY, JSON.stringify(settings))
    return Response.json(answer(settings))
  }
}
