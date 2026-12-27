import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { sendTestPushMutation } from '@/api/generated/@tanstack/react-query.gen'
import { createPushSubscription } from '@/api/generated/sdk.gen'
import { FreezerReminders } from './FreezerReminders'
import {
  getPushSupport,
  hasDeviceSubscription,
  PermissionDeniedError,
  type PushSupport,
  subscribeToPush,
  VAPID_PUBLIC_KEY
} from './push'
import { ThawReminders } from './ThawReminders'

const DEVICE_KEY = [
  'push',
  'device'
] as const

interface PushPanelProps {
  vapidPublicKey?: string
  support?: PushSupport
  /** Whether notifications are on for this device. Read from the browser when left out. */
  deviceOn?: boolean
}

/**
 * Web push spike (#2): turn on notifications for this device, then ask the
 * backend to send a test push to every subscribed device.
 */
export function PushPanel({
  vapidPublicKey = VAPID_PUBLIC_KEY,
  support = getPushSupport(),
  deviceOn
}: PushPanelProps) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const device = useQuery({
    queryKey: DEVICE_KEY,
    queryFn: hasDeviceSubscription,
    enabled: deviceOn === undefined && support === 'supported'
  })
  const showReminders = deviceOn ?? device.data === true
  const subscribe = useMutation({
    mutationFn: async () => {
      const body = await subscribeToPush(vapidPublicKey)
      await createPushSubscription({
        body,
        throwOnError: true
      })
    },
    onSuccess: () =>
      queryClient.invalidateQueries({
        queryKey: DEVICE_KEY
      })
  })
  const testPush = useMutation(sendTestPushMutation())

  return (
    <section aria-labelledby="push-heading">
      <h2 id="push-heading">{t('push.heading')}</h2>
      {!vapidPublicKey ? (
        <p role="alert">{t('push.notConfigured')}</p>
      ) : support === 'needs-install' ? (
        <p>{t('push.needsInstall')}</p>
      ) : support === 'unsupported' ? (
        <p role="alert">{t('push.unsupported')}</p>
      ) : (
        <>
          <p>
            <button
              type="button"
              onClick={() => subscribe.mutate()}
              disabled={subscribe.isPending}
            >
              {subscribe.isPending ? t('push.turningOn') : t('push.turnOn')}
            </button>
          </p>
          {subscribe.isSuccess && <p role="status">{t('push.turnedOn')}</p>}
          {subscribe.isError && (
            <p role="alert">
              {subscribe.error instanceof PermissionDeniedError
                ? t('push.blocked')
                : t('push.turnOnFailed')}
            </p>
          )}
        </>
      )}

      {showReminders ? (
        <div className="my-4 grid gap-4">
          <ThawReminders />
          <FreezerReminders />
        </div>
      ) : null}

      <p>
        <button
          type="button"
          onClick={() => testPush.mutate({})}
          disabled={testPush.isPending}
        >
          {testPush.isPending ? t('push.sendingTest') : t('push.sendTest')}
        </button>
      </p>
      {testPush.isSuccess && (
        <p role="status">
          {t('push.testSent', {
            count: testPush.data.sent
          })}
        </p>
      )}
      {testPush.isError && <p role="alert">{t('push.testFailed')}</p>}
    </section>
  )
}
