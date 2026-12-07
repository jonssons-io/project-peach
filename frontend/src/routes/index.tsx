import { createFileRoute } from '@tanstack/react-router'
import { PushPanel } from '@/features/push/PushPanel'
import { StatusPage } from '@/features/status/StatusPage'

export const Route = createFileRoute('/')({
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
