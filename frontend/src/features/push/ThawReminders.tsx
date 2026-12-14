import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { cn } from '@/lib/utils'
import {
  saveThawReminders,
  thawRemindersQueryKey,
  thawRemindersQueryOptions
} from './thaw-api'

/**
 * The "Tinapåminnelser" switch (#245): whether this member gets a push when
 * something frozen should be taken out (#31). It belongs to the member and
 * applies to all their devices, so it is saved on the server, not on the
 * device. Show it only when notifications are on for this device.
 */
export function ThawReminders() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const reminders = useQuery(thawRemindersQueryOptions())
  const save = useMutation({
    mutationFn: saveThawReminders,
    // The switch moves at once; it goes back if the save fails.
    onMutate: async (next) => {
      await queryClient.cancelQueries({
        queryKey: thawRemindersQueryKey
      })
      const previous = queryClient.getQueryData(thawRemindersQueryKey)
      queryClient.setQueryData(thawRemindersQueryKey, next)
      return {
        previous
      }
    },
    onError: (_error, _next, context) => {
      queryClient.setQueryData(thawRemindersQueryKey, context?.previous)
    },
    onSettled: () =>
      queryClient.invalidateQueries({
        queryKey: thawRemindersQueryKey
      })
  })

  const enabled = reminders.data?.enabled ?? false

  return (
    <div className="grid gap-1.5">
      <div className="flex items-center justify-between gap-3">
        <span
          id="thaw-reminders-label"
          className="font-medium text-sm"
        >
          {t('push.thaw.label')}
        </span>
        <button
          type="button"
          role="switch"
          aria-checked={enabled}
          aria-labelledby="thaw-reminders-label"
          aria-describedby="thaw-reminders-description"
          disabled={!reminders.data}
          onClick={() =>
            save.mutate({
              enabled: !enabled
            })
          }
          className={cn(
            'relative h-6 w-11 shrink-0 cursor-pointer rounded-full transition-colors disabled:cursor-not-allowed disabled:opacity-50',
            enabled ? 'bg-primary' : 'bg-input'
          )}
        >
          <span
            aria-hidden="true"
            className={cn(
              'absolute top-0.5 left-0.5 size-5 rounded-full bg-background shadow transition-transform',
              enabled && 'translate-x-5'
            )}
          />
        </button>
      </div>
      <p
        id="thaw-reminders-description"
        className="text-muted-foreground text-xs"
      >
        {t('push.thaw.description')}
      </p>
      {reminders.isError ? (
        <p
          role="alert"
          className="text-destructive text-xs"
        >
          {t('push.thaw.loadFailed')}
        </p>
      ) : null}
      {save.isError ? (
        <p
          role="alert"
          className="text-destructive text-xs"
        >
          {t('push.thaw.saveFailed')}
        </p>
      ) : null}
    </div>
  )
}
