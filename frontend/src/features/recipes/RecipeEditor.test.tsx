// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { StrictMode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { client } from '@/api/generated/client.gen'
import { createMockHandler } from '@/features/ingredients/mock-api'
import { createRecipeMockHandler, seedRecipes } from './mock-api'
import { RecipeEditor } from './RecipeEditor'

vi.mock('@clerk/react', () => ({
  useOrganization: () => ({
    organization: {
      id: 'org-test'
    }
  })
}))

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('RecipeEditor', () => {
  // Regression: the form's defaults used to be rebuilt on every render,
  // which reset the form in a loop ("Maximum update depth exceeded").
  it('opens a recipe to edit without looping', async () => {
    const handlers = [
      createMockHandler(),
      createRecipeMockHandler()
    ]
    client.setConfig({
      baseUrl: 'https://api.test',
      fetch: vi.fn<typeof fetch>(async (input) => {
        for (const handle of handlers) {
          const response = await handle((input as Request).clone())
          if (response) return response
        }
        return new Response(null, {
          status: 404
        })
      })
    })
    const errors = vi.spyOn(console, 'error').mockImplementation(() => {})

    render(
      <StrictMode>
        <QueryClientProvider client={new QueryClient()}>
          <RecipeEditor
            recipe={seedRecipes()[0]}
            onCancel={() => {}}
            onSaved={() => {}}
          />
        </QueryClientProvider>
      </StrictMode>
    )

    expect(await screen.findByDisplayValue('Fläskfilé')).toBeTruthy()
    expect(
      errors.mock.calls.some((call) =>
        String(call[0]).includes('Maximum update depth')
      )
    ).toBe(false)
  })
})
