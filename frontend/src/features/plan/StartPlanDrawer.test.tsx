// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { tk } from '@/test/tk'
import type { PlanLengthSuggestion } from './api'
import { StartPlanDrawer } from './StartPlanDrawer'

// What the backend answers; null makes the request fail.
const api = vi.hoisted(() => ({
  suggestion: null as PlanLengthSuggestion | null
}))

vi.mock('./api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./api')>()),
  planLengthSuggestionQueryOptions: () => ({
    queryKey: [
      'plans',
      'length-suggestion'
    ],
    queryFn: async () => {
      if (!api.suggestion) throw new Error('501')
      return api.suggestion
    },
    retry: false
  })
}))

afterEach(cleanup)

function renderDrawer() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <StartPlanDrawer
        open
        onOpenChange={() => {}}
        confirmed={null}
      />
    </QueryClientProvider>
  )
}

describe('StartPlanDrawer (#75)', () => {
  it("waits for the freezer's suggestion, then prefills the period", async () => {
    api.suggestion = {
      freezerDinners: 9,
      days: 9
    }
    renderDrawer()
    expect(screen.getByText(tk('common.loading'))).toBeTruthy()
    expect(
      await screen.findByText(
        tk('planForms.startPlanForm.length', {
          count: 9
        })
      )
    ).toBeTruthy()
  })

  it('opens with two weeks when the suggestion fails', async () => {
    api.suggestion = null
    renderDrawer()
    expect(
      await screen.findByText(
        tk('planForms.startPlanForm.length', {
          count: 14
        })
      )
    ).toBeTruthy()
    expect(
      screen.queryByText(tk('planForms.startPlanForm.freezerCoversHelp'))
    ).toBeNull()
  })
})
