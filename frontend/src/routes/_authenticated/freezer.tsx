import { createFileRoute } from '@tanstack/react-router'
import { FreezerPage } from '@/features/freezer/FreezerPage'

export const Route = createFileRoute('/_authenticated/freezer')({
  component: FreezerPage
})
