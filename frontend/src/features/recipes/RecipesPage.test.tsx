// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import {
  createMemoryHistory,
  createRootRoute,
  createRouter,
  RouterProvider
} from '@tanstack/react-router'
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { client } from '@/api/generated/client.gen'
import { createMockHandler } from '@/features/ingredients/mock-api'
import { createRecipeMockHandler } from './mock-api'
import { type RecipePaneTarget, RecipesPage } from './RecipesPage'

vi.mock('@clerk/react', () => ({
  useOrganization: () => ({
    organization: null
  })
}))

function renderPage(pane: RecipePaneTarget | null = null) {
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
  const router = createRouter({
    routeTree: createRootRoute({
      component: () => <RecipesPage pane={pane} />
    }),
    history: createMemoryHistory()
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
      <RouterProvider router={router} />
    </QueryClientProvider>
  )
}

async function row(name: string) {
  const link = await screen.findByRole('link', {
    name: new RegExp(`^${name}`)
  })
  return link.closest('li') as HTMLElement
}

afterEach(() => {
  cleanup()
})

describe('RecipesPage', () => {
  it('lists recipes A–Ö with time and servings', async () => {
    renderPage()
    await screen.findByText('Baconwraps')
    const names = (section: string) =>
      within(
        screen.getByRole('region', {
          name: section
        })
      )
        .getAllByRole('link')
        .map((link) => link.querySelector('.font-medium')?.textContent)
    expect(names('Huvudrätter')).toEqual([
      'Baconwraps',
      'Fläskfilé med gräddsås',
      'Köttfärssås'
    ])
    // Sides get a section of their own, under the mains.
    expect(names('Tillbehör')).toEqual([
      'Ugnsrostad broccoli'
    ])
    const wraps = await row('Baconwraps')
    expect(within(wraps).getByText('20 minuter')).toBeTruthy()
    expect(within(wraps).getByText('2 portioner')).toBeTruthy()
  })

  it('shows the main family emoji, the tags, and several families by name', async () => {
    renderPage()
    const sauce = await row('Köttfärssås')
    // Nötfärs comes before bacon, so Nöt is the emoji; both are named.
    expect(await within(sauce).findByText('🐮')).toBeTruthy()
    expect(within(sauce).getByText('Nöt, Fläsk')).toBeTruthy()
    expect(within(sauce).getByText('Restvänlig')).toBeTruthy()
    expect(within(sauce).getByText('Går att frysa')).toBeTruthy()

    const wraps = await row('Baconwraps')
    // One family: just its emoji, no names line.
    expect(await within(wraps).findByText('🐷')).toBeTruthy()
    expect(within(wraps).queryByText('Fläsk')).toBeNull()
    expect(within(wraps).queryByText('Restvänlig')).toBeNull()
    expect(within(wraps).queryByText('Går att frysa')).toBeNull()
  })

  it('filters by name', async () => {
    renderPage()
    await screen.findByText('Baconwraps')
    fireEvent.change(screen.getByRole('searchbox'), {
      target: {
        value: 'fläsk'
      }
    })
    expect(screen.queryByText('Baconwraps')).toBeNull()
    expect(screen.getByText('Fläskfilé med gräddsås')).toBeTruthy()
  })

  it('opens a recipe in the pane and marks it in the list', async () => {
    renderPage({
      kind: 'recipe',
      recipeId: 'rec-wraps',
      editing: false
    })
    const pane = await screen.findByRole('region', {
      name: 'Receptet'
    })
    expect(
      await within(pane).findByRole('heading', {
        name: 'Baconwraps'
      })
    ).toBeTruthy()
    const link = (await row('Baconwraps')).querySelector('a')
    expect(link?.getAttribute('aria-current')).toBe('true')
  })

  it('edits the recipe in place in the pane', async () => {
    renderPage({
      kind: 'recipe',
      recipeId: 'rec-wraps',
      editing: true
    })
    const pane = await screen.findByRole('region', {
      name: 'Receptet'
    })
    expect(
      await within(pane).findByRole('heading', {
        name: 'Redigera recept'
      })
    ).toBeTruthy()
    expect(await within(pane).findByDisplayValue('Baconwraps')).toBeTruthy()
  })
})
