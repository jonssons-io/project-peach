import { t } from '@/lib/i18n'
import { isNetworkFailure } from './problem'

/**
 * What to say when a save had no signal (#354), or undefined when it failed
 * for another reason. Only the change queues and the plan edits wait on the
 * phone; anything else isn't saved, and must say so.
 */
export function offlineSaveMessage(error: unknown): string | undefined {
  return isNetworkFailure(error) ? t('offline.notSaved') : undefined
}

/** The same for removing something. */
export function offlineRemoveMessage(error: unknown): string | undefined {
  return isNetworkFailure(error) ? t('offline.notRemoved') : undefined
}
