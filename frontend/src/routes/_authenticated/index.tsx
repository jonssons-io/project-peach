import { createFileRoute } from '@tanstack/react-router'
import { StatusPage } from '@/features/status/StatusPage'

export const Route = createFileRoute('/_authenticated/')({
  component: StatusPage
})
