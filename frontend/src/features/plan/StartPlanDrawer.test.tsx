// @vitest-environment jsdom
import { QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { createQueryClient } from '@/integrations/tanstack-query/root-provider'
import { serveMockBackend } from '@/test/mock-backend'
import { tk } from '@/test/tk'
import type { PlanLengthSuggestion } from './api'
import { StartPlanDrawer } from './StartPlanDrawer'

// What the backend answers for the suggestion; null makes it fail.
let suggestion: PlanLengthSuggestion | null = null

beforeEach(async () => {
  await serveMockBackend({
    intercept: (request) => {
      if (!request.url.includes('/plans/length-suggestion')) return undefined
      return suggestion
        ? Response.json(suggestion)
        : Response.json(
            {
              status: 501
            },
            {
              status: 501
            }
          )
    }
  })
})

afterEach(cleanup)

function renderDrawer() {
  render(
    <QueryClientProvider client={createQueryClient()}>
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
    suggestion = {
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
    suggestion = null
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
