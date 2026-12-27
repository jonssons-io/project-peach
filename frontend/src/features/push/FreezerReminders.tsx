import { useTranslation } from 'react-i18next'
import {
  freezerRemindersQueryKey,
  loadFreezerReminders,
  saveFreezerReminders
} from './freezer-api'
import { ReminderSwitch } from './ReminderSwitch'

/**
 * Whether this member gets the monthly push about something in the freezer
 * that no recipe uses (#393).
 */
export function FreezerReminders() {
  const { t } = useTranslation()
  return (
    <ReminderSwitch
      id="freezer-reminders"
      queryKey={freezerRemindersQueryKey}
      onLoad={loadFreezerReminders}
      onSave={saveFreezerReminders}
      label={t('push.freezer.label')}
      description={t('push.freezer.description')}
      loadFailed={t('push.freezer.loadFailed')}
      saveFailed={t('push.freezer.saveFailed')}
    />
  )
}
