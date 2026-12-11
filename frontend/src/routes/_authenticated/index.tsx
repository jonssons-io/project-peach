import { createFileRoute } from '@tanstack/react-router'
import { isDay } from '@/features/plan/dates'
import { PlanPage } from '@/features/plan/PlanPage'

type PlanSearch = {
  /**
   * YYYY-MM-DD: show the plan covering this day, with the day marked. The
   * Google Calendar entries link here (#83).
   */
  day?: string
}

export const Route = createFileRoute('/_authenticated/')({
  validateSearch: (search: Record<string, unknown>): PlanSearch =>
    typeof search.day === 'string' && isDay(search.day)
      ? {
          day: search.day
        }
      : {},
  component: PlanPage
})
