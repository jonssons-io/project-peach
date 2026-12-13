// An in-memory stand-in for GET and PUT /api/v1/push/thaw-reminders until
// the backend (#244) serves them. TODO(#244): delete once the backend is
// live. It is loaded only when VITE_MOCK_API=true (see src/api/mocks.ts).
// The choice is kept in localStorage, so it survives a reload.
import { THAW_REMINDERS_PATH, type ThawReminders } from './thaw-api'

const STORAGE_KEY = 'peach.mock.thawReminders'

function read(): ThawReminders {
  try {
    const stored = localStorage.getItem(STORAGE_KEY)
    if (stored) return JSON.parse(stored) as ThawReminders
  } catch {
    // Fall through to the default.
  }
  return {
    enabled: true
  }
}

export function createThawMockHandler() {
  return async (request: Request): Promise<Response | undefined> => {
    if (new URL(request.url).pathname !== THAW_REMINDERS_PATH) return undefined
    const method = request.method.toUpperCase()
    if (method === 'GET') return Response.json(read())
    if (method !== 'PUT') return undefined
    const body = (await request.json()) as ThawReminders
    const saved: ThawReminders = {
      enabled: body.enabled === true
    }
    localStorage.setItem(STORAGE_KEY, JSON.stringify(saved))
    return Response.json(saved)
  }
}
