// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { client } from '@/api/generated/client.gen'
import { REC_FLASKFILE } from '@/api/mock-ids'
import { createMockHandler } from '@/features/ingredients/mock-api'
import { createRecipeMockHandler } from '@/features/recipes/mock-api'
import { tk } from '@/test/tk'
import { RecipeDrawer } from './RecipeDrawer'

afterEach(cleanup)

function renderDrawer() {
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
  render(
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: {
            queries: {
              retry: false
            }
          }
        })
      }
    >
      <RecipeDrawer
        open
        target={{
          recipeId: REC_FLASKFILE,
          servings: 6,
          description: 'Tis 15 dec'
        }}
        onOpenChange={() => {}}
      />
    </QueryClientProvider>
  )
}

describe('RecipeDrawer (#67)', () => {
  it('shows the recipe for the day’s servings, and opens a side in place', async () => {
    renderDrawer()
    expect(
      await screen.findByRole('heading', {
        name: 'Fläskfilé med gräddsås'
      })
    ).toBeTruthy()
    expect(screen.getByText('Tis 15 dec')).toBeTruthy()
    expect(
      (
        screen.getByRole('combobox', {
          name: tk('recipes.view.servingsLabel')
        }) as HTMLSelectElement
      ).value
    ).toBe('6')

    // The side recipe opens in the drawer, not on its page.
    fireEvent.click(
      screen.getByRole('button', {
        name: /Ugnsrostad broccoli/
      })
    )
    expect(
      await screen.findByRole('heading', {
        name: 'Ugnsrostad broccoli'
      })
    ).toBeTruthy()
    expect(screen.getByText(tk('planForms.recipeDrawer.side'))).toBeTruthy()
    // For as many as its main is shown for (#338).
    expect(
      (
        screen.getByRole('combobox', {
          name: tk('recipes.view.servingsLabel')
        }) as HTMLSelectElement
      ).value
    ).toBe('6')

    // The side lists its mains, which open in place too (#73).
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Fläskfilé med gräddsås'
      })
    )
    expect(
      await screen.findByRole('heading', {
        name: 'Fläskfilé med gräddsås'
      })
    ).toBeTruthy()
    // Only the main's sides heading says Tillbehör, not the drawer's title.
    expect(screen.queryByText(tk('planForms.recipeDrawer.side'))).toBeNull()
    expect(
      screen
        .getAllByText(tk('recipes.view.sides'))
        .map((element) => element.tagName)
    ).toEqual([
      'H3'
    ])
  })
})
