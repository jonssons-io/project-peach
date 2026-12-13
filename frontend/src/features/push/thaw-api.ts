// PROVISIONAL (#245): the thaw reminder preference isn't in
// backend/openapi/peach.yaml yet (#244's contract PR publishes it). These
// hand-written types and calls follow the assumed contract posted on #244
// (13 Dec 2026). TODO(#244): once the contract is merged, regenerate the
// client and replace this file's types and request functions with the
// generated ones; the query options and the mutation below are the only
// thing the UI imports.
//
// The shape assumed here (per user, for all their devices, on by default):
//   GET /api/v1/push/thaw-reminders -> { enabled: boolean }
//   PUT /api/v1/push/thaw-reminders { enabled } -> { enabled } (the saved value)
import { queryOptions } from '@tanstack/react-query'
import { client } from '@/api/generated/client.gen'

export type ThawReminders = {
  enabled: boolean
}

export const THAW_REMINDERS_PATH = '/api/v1/push/thaw-reminders'

export const thawRemindersQueryKey = [
  'push',
  'thaw-reminders'
] as const

const bearer = [
  {
    scheme: 'bearer',
    type: 'http'
  }
] as const

export async function getThawReminders(): Promise<ThawReminders> {
  const { data } = await client.get<
    {
      200: ThawReminders
    },
    unknown,
    true
  >({
    security: bearer,
    url: THAW_REMINDERS_PATH,
    throwOnError: true
  })
  return data
}

export async function saveThawReminders(
  body: ThawReminders
): Promise<ThawReminders> {
  const { data } = await client.put<
    {
      200: ThawReminders
    },
    unknown,
    true
  >({
    security: bearer,
    url: THAW_REMINDERS_PATH,
    body,
    headers: {
      'Content-Type': 'application/json'
    },
    throwOnError: true
  })
  return data
}

export const thawRemindersQueryOptions = () =>
  queryOptions({
    queryKey: thawRemindersQueryKey,
    queryFn: getThawReminders
  })
