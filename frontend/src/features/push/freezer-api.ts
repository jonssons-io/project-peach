// The freezer reminder preference (#393, contract #392): per member, for all
// their devices, on by default. Separate from the thaw reminders' one, and
// works the same way.
import {
  getFreezerReminders,
  updateFreezerReminders
} from '@/api/generated/sdk.gen'
import type { FreezerReminders } from '@/api/generated/types.gen'

export const freezerRemindersQueryKey = [
  'push',
  'freezer-reminders'
] as const

export async function loadFreezerReminders(): Promise<FreezerReminders> {
  const { data } = await getFreezerReminders({
    throwOnError: true
  })
  return data
}

export async function saveFreezerReminders(
  body: FreezerReminders
): Promise<FreezerReminders> {
  const { data } = await updateFreezerReminders({
    body,
    throwOnError: true
  })
  return data
}
