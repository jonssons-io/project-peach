// The thaw reminder preference (#245, contract #244/#252): per member, for
// all their devices, on by default. Reading it writes nothing, and it works
// for a member with no subscribed device. The query options below are what
// the UI imports.
import { queryOptions } from '@tanstack/react-query'
import { getThawReminders, updateThawReminders } from '@/api/generated/sdk.gen'
import type { ThawReminders } from '@/api/generated/types.gen'

export type { ThawReminders }

export const thawRemindersQueryKey = [
  'push',
  'thaw-reminders'
] as const

export const thawRemindersQueryOptions = () =>
  queryOptions({
    queryKey: thawRemindersQueryKey,
    queryFn: async () => {
      const { data } = await getThawReminders({
        throwOnError: true
      })
      return data
    }
  })

export async function saveThawReminders(
  body: ThawReminders
): Promise<ThawReminders> {
  const { data } = await updateThawReminders({
    body,
    throwOnError: true
  })
  return data
}
