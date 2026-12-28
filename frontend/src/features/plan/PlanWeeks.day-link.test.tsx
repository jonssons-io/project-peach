// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { seedRecipes } from '@/features/recipes/mock-api'
import type { Plan } from './api'
import { PlanWeeks } from './PlanWeeks'

vi.mock('@tanstack/react-router', () => ({
  Link: ({ children }: { children: ReactNode }) => <a href="/">{children}</a>
}))

afterEach(cleanup)

const plan: Plan = {
  id: 'plan-1',
  firstDay: '2026-12-19',
  lastDay: '2026-12-20',
  status: 'active',
  keepLaterDinners: null,
  keepHandAddedDinners: null,
  days: [
    {
      date: '2026-12-19',
      noSuitableOption: null,
      brokenRules: [],
      swapDates: [],
      dinner: null
    },
    {
      date: '2026-12-20',
      noSuitableOption: null,
      brokenRules: [],
      swapDates: [],
      dinner: null
    }
  ]
}

describe('PlanWeeks with a day from a calendar link (#83)', () => {
  it('marks the day and scrolls to it', () => {
    const scrollIntoView = vi.fn()
    Element.prototype.scrollIntoView = scrollIntoView
    render(
      <PlanWeeks
        plan={plan}
        recipes={seedRecipes()}
        today="2026-12-01"
        highlightDay="2026-12-20"
      />
    )
    const days = screen.getAllByRole('listitem')
    expect(days[0].getAttribute('aria-current')).toBeNull()
    expect(days[1].getAttribute('aria-current')).toBe('date')
    expect(scrollIntoView).toHaveBeenCalledTimes(1)
  })
})
