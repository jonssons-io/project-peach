// The thaw reminder preference (#245, contract #244/#252): per member, for
// all their devices, on by default. Reading it writes nothing, and it works
// for a member with no subscribed device.
import { getThawReminders, updateThawReminders } from '@/api/generated/sdk.gen'
import type { ThawReminders } from '@/api/generated/types.gen'

export type { ThawReminders }

export const thawRemindersQueryKey = [
  'push',
  'thaw-reminders'
] as const

export async function loadThawReminders(): Promise<ThawReminders> {
  const { data } = await getThawReminders({
    throwOnError: true
  })
  return data
}

export async function saveThawReminders(
  body: ThawReminders
): Promise<ThawReminders> {
  const { data } = await updateThawReminders({
    body,
    throwOnError: true
  })
  return data
}
