import { createFileRoute } from '@tanstack/react-router'
import { PushPanel } from '@/features/push/PushPanel'
import { StatusPage } from '@/features/status/StatusPage'

/** Backend status and the push notification test, moved off the home page in #59. */
export const Route = createFileRoute('/_authenticated/status')({
  component: SystemStatusPage
})

function SystemStatusPage() {
  return (
    <>
      <StatusPage />
      <PushPanel />
    </>
  )
}
