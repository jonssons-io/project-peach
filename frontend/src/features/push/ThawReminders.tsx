import { useTranslation } from 'react-i18next'
import { ReminderSwitch } from './ReminderSwitch'
import {
  loadThawReminders,
  saveThawReminders,
  thawRemindersQueryKey
} from './thaw-api'

/**
 * Whether this member gets a push when something frozen should be taken out
 * (#31, #245).
 */
export function ThawReminders() {
  const { t } = useTranslation()
  return (
    <ReminderSwitch
      id="thaw-reminders"
      queryKey={thawRemindersQueryKey}
      onLoad={loadThawReminders}
      onSave={saveThawReminders}
      label={t('push.thaw.label')}
      description={t('push.thaw.description')}
      loadFailed={t('push.thaw.loadFailed')}
      saveFailed={t('push.thaw.saveFailed')}
    />
  )
}
