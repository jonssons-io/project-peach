// The mock of the freezer reminder preference (#393): on until the member
// saves otherwise, and reading it writes nothing. The pushes themselves come
// from the backend, so the mock sends none.
import type { FreezerRemindersInput } from '@/api/generated/types.gen'

export function createFreezerRemindersMockHandler() {
  let enabled = true
  return async (request: Request): Promise<Response | undefined> => {
    const { pathname } = new URL(request.url)
    if (pathname !== '/api/v1/push/freezer-reminders') return undefined
    const method = request.method.toUpperCase()
    if (method === 'PUT') {
      const body = (await request.json()) as FreezerRemindersInput
      enabled = body.enabled
    } else if (method !== 'GET') return undefined
    return Response.json({
      enabled
    })
  }
}
