import { createFileRoute } from '@tanstack/react-router'
import { PushPanel } from '@/features/push/PushPanel'
import { StatusPage } from '@/features/status/StatusPage'

export const Route = createFileRoute('/_authenticated/')({
  component: HomePage
})

function HomePage() {
  return (
    <>
      <StatusPage />
      <PushPanel />
    </>
  )
}
