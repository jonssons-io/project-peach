import { useMutation } from '@tanstack/react-query'
import { sendTestPushMutation } from '@/api/generated/@tanstack/react-query.gen'
import { createPushSubscription } from '@/api/generated/sdk.gen'
import {
  getPushSupport,
  PermissionDeniedError,
  type PushSupport,
  subscribeToPush,
  VAPID_PUBLIC_KEY
} from './push'

interface PushPanelProps {
  vapidPublicKey?: string
  support?: PushSupport
}

/**
 * Web push spike (#2): turn on notifications for this device, then ask the
 * backend to send a test push to every subscribed device.
 */
export function PushPanel({
  vapidPublicKey = VAPID_PUBLIC_KEY,
  support = getPushSupport()
}: PushPanelProps) {
  const subscribe = useMutation({
    mutationFn: async () => {
      const body = await subscribeToPush(vapidPublicKey)
      await createPushSubscription({
        body,
        throwOnError: true
      })
    }
  })
  const testPush = useMutation(sendTestPushMutation())

  return (
    <section aria-labelledby="push-heading">
      <h2 id="push-heading">Notifications</h2>
      {!vapidPublicKey ? (
        <p role="alert">
          Push is not configured: VITE_VAPID_PUBLIC_KEY is not set.
        </p>
      ) : support === 'needs-install' ? (
        <p>
          On iPhone, notifications only work in the installed app. Tap Share,
          then Add to Home Screen, and open Foodie from there.
        </p>
      ) : support === 'unsupported' ? (
        <p role="alert">This browser can't receive push notifications.</p>
      ) : (
        <>
          <p>
            <button
              type="button"
              onClick={() => subscribe.mutate()}
              disabled={subscribe.isPending}
            >
              {subscribe.isPending ? 'Turning on…' : 'Turn on notifications'}
            </button>
          </p>
          {subscribe.isSuccess && (
            <p role="status">Notifications are on for this device.</p>
          )}
          {subscribe.isError && (
            <p role="alert">
              {subscribe.error instanceof PermissionDeniedError
                ? 'Notifications are blocked. Allow them for Foodie in the settings, then try again.'
                : 'Could not turn on notifications.'}
            </p>
          )}
        </>
      )}

      <p>
        <button
          type="button"
          onClick={() => testPush.mutate({})}
          disabled={testPush.isPending}
        >
          {testPush.isPending ? 'Sending…' : 'Send test push'}
        </button>
      </p>
      {testPush.isSuccess && (
        <p role="status">
          Test push sent to {testPush.data.sent}{' '}
          {testPush.data.sent === 1 ? 'device' : 'devices'}. Close the app to
          check it arrives.
        </p>
      )}
      {testPush.isError && <p role="alert">Could not send the test push.</p>}
    </section>
  )
}
