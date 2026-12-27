import {
  type QueryKey,
  useMutation,
  useQuery,
  useQueryClient
} from '@tanstack/react-query'
import { offlineSaveMessage } from '@/api/offline'
import { cn } from '@/lib/utils'

type Preference = {
  enabled: boolean
}

/**
 * A switch for one kind of reminder push. The choice belongs to the member
 * and applies to all their devices, so it is saved on the server, not on the
 * device. Show it only when notifications are on for this device.
 */
export function ReminderSwitch({
  id,
  queryKey,
  onLoad,
  onSave,
  label,
  description,
  loadFailed,
  saveFailed
}: {
  /** Ties the label and the description to the switch. */
  id: string
  queryKey: QueryKey
  onLoad: () => Promise<Preference>
  onSave: (next: Preference) => Promise<Preference>
  label: string
  description: string
  loadFailed: string
  saveFailed: string
}) {
  const queryClient = useQueryClient()
  const reminders = useQuery({
    queryKey,
    queryFn: onLoad
  })
  const save = useMutation({
    mutationFn: onSave,
    // The switch moves at once; it goes back if the save fails.
    onMutate: async (next) => {
      await queryClient.cancelQueries({
        queryKey
      })
      const previous = queryClient.getQueryData(queryKey)
      queryClient.setQueryData(queryKey, next)
      return {
        previous
      }
    },
    onError: (_error, _next, context) => {
      queryClient.setQueryData(queryKey, context?.previous)
    },
    onSettled: () =>
      queryClient.invalidateQueries({
        queryKey
      })
  })

  const enabled = reminders.data?.enabled ?? false

  return (
    <div className="grid gap-1.5">
      <div className="flex items-center justify-between gap-3">
        <span
          id={`${id}-label`}
          className="font-medium text-sm"
        >
          {label}
        </span>
        <button
          type="button"
          role="switch"
          aria-checked={enabled}
          aria-labelledby={`${id}-label`}
          aria-describedby={`${id}-description`}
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
        id={`${id}-description`}
        className="text-muted-foreground text-xs"
      >
        {description}
      </p>
      {reminders.isError ? (
        <p
          role="alert"
          className="text-destructive text-xs"
        >
          {loadFailed}
        </p>
      ) : null}
      {save.isError ? (
        <p
          role="alert"
          className="text-destructive text-xs"
        >
          {offlineSaveMessage(save.error) ?? saveFailed}
        </p>
      ) : null}
    </div>
  )
}
