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
import { REC_WRAPS } from '@/api/mock-ids'
import { createMockHandler } from '@/features/ingredients/mock-api'
import { tk } from '@/test/tk'
import { createRecipeMockHandler, seedRecipes } from './mock-api'
import { type RecipePaneTarget, RecipesPage } from './RecipesPage'
import { RECIPE_STEPS } from './steps'

vi.mock('@clerk/react', () => ({
  useOrganization: () => ({
    organization: null
  })
}))

function renderPage(
  pane: RecipePaneTarget | null = null,
  recipes = seedRecipes()
) {
  const handlers = [
    createMockHandler(),
    createRecipeMockHandler(recipes)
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
  it('keeps the list behind the open pane from scrolling on a phone (#356)', async () => {
    const locked = () =>
      document.documentElement.classList.contains('max-lg:overflow-hidden')
    renderPage()
    await screen.findByText('Baconwraps')
    expect(locked()).toBe(false)
    cleanup()
    renderPage({
      kind: 'new'
    })
    await screen.findByText('Baconwraps')
    expect(locked()).toBe(true)
    cleanup()
    expect(locked()).toBe(false)
  })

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
    expect(names(tk('recipes.page.mains'))).toEqual([
      'Baconwraps',
      'Fläskfilé med gräddsås',
      'Köttfärssås'
    ])
    // Sides get a section of their own, under the mains.
    expect(names(tk('recipes.page.sides'))).toEqual([
      'Ugnsrostad broccoli'
    ])
    const wraps = await row('Baconwraps')
    expect(
      within(wraps).getByText(
        tk('recipes.list.minutesLong', {
          minutes: 20
        })
      )
    ).toBeTruthy()
    expect(
      within(wraps).getByText(
        tk('recipes.list.servingsLong', {
          servings: 2
        })
      )
    ).toBeTruthy()
  })

  it('shows the emoji, the tags and the main protein', async () => {
    renderPage()
    const sauce = await row('Köttfärssås')
    // Its own emoji, and the main protein (nötfärs, not the bacon).
    expect(within(sauce).getByText('🍝')).toBeTruthy()
    expect(await within(sauce).findByText('Nötfärs')).toBeTruthy()
    expect(within(sauce).queryByText('Bacon')).toBeNull()
    expect(
      within(sauce).getByText(tk('recipes.tags.leftoverFriendly'))
    ).toBeTruthy()
    expect(within(sauce).getByText(tk('recipes.tags.freezable'))).toBeTruthy()

    const pork = await row('Fläskfilé med gräddsås')
    // No emoji of its own: the main protein family's.
    expect(await within(pork).findByText('🐷')).toBeTruthy()
    expect(within(pork).queryByText(tk('recipes.tags.freezable'))).toBeNull()

    const wraps = await row('Baconwraps')
    expect(within(wraps).getByText('Fest')).toBeTruthy()
    expect(
      within(wraps).queryByText(tk('recipes.tags.leftoverFriendly'))
    ).toBeNull()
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
      recipeId: REC_WRAPS,
      editing: false
    })
    const pane = await screen.findByRole('region', {
      name: tk('recipes.page.paneLabel')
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
      recipeId: REC_WRAPS,
      editing: true
    })
    const pane = await screen.findByRole('region', {
      name: tk('recipes.page.paneLabel')
    })
    expect(
      await within(pane).findByRole('heading', {
        name: tk('recipes.pane.titleEditNamed', {
          name: 'Baconwraps'
        })
      })
    ).toBeTruthy()
    const name = await within(pane).findByDisplayValue('Baconwraps')
    fireEvent.change(name, {
      target: {
        value: 'Laxpasta '
      }
    })
    expect(
      within(pane).getByRole('heading', {
        name: tk('recipes.pane.titleEditNamed', {
          name: 'Laxpasta'
        })
      })
    ).toBeTruthy()
  })

  it('names a new recipe in the title in every step (#380)', async () => {
    renderPage({
      kind: 'new'
    })
    const pane = await screen.findByRole('region', {
      name: tk('recipes.page.paneLabel')
    })
    const title = (name: string) =>
      within(pane).queryByRole('heading', {
        name
      })
    const input = await within(pane).findByPlaceholderText(
      tk('recipes.form.name.placeholder')
    )
    expect(title(tk('recipes.pane.titleNew'))).toBeTruthy()

    const type = (value: string) =>
      fireEvent.change(input, {
        target: {
          value
        }
      })
    type('Laxpasta')
    const named = tk('recipes.pane.titleNewNamed', {
      name: 'Laxpasta'
    })
    for (const step of RECIPE_STEPS) {
      fireEvent.click(
        within(pane).getByRole('button', {
          name: new RegExp(tk(`recipes.form.steps.${step}.name`))
        })
      )
      expect(
        pane.querySelector(`[data-step="${step}"]`)?.hasAttribute('hidden')
      ).toBe(false)
      expect(title(named)).toBeTruthy()
    }

    type(' ')
    expect(title(tk('recipes.pane.titleNew'))).toBeTruthy()
  })

  it('shows a heart on favourites only, and filters to them with the search', async () => {
    const recipes = seedRecipes().map((recipe) => ({
      ...recipe,
      favourite: recipe.id !== REC_WRAPS
    }))
    renderPage(null, recipes)
    const heart = tk('recipes.tags.favourite')
    expect(within(await row('Köttfärssås')).getByText(heart)).toBeTruthy()
    expect(within(await row('Baconwraps')).queryByText(heart)).toBeNull()

    const filter = screen.getByRole('button', {
      name: tk('recipes.page.favourites')
    })
    fireEvent.click(filter)
    expect(filter.getAttribute('aria-pressed')).toBe('true')
    expect(screen.queryByText('Baconwraps')).toBeNull()
    expect(screen.getByText('Köttfärssås')).toBeTruthy()

    const search = screen.getByRole('searchbox')
    fireEvent.change(search, {
      target: {
        value: 'fläsk'
      }
    })
    expect(screen.queryByText('Köttfärssås')).toBeNull()
    expect(screen.getByText('Fläskfilé med gräddsås')).toBeTruthy()
    fireEvent.change(search, {
      target: {
        value: 'bacon'
      }
    })
    expect(screen.getByText(tk('recipes.page.noFavourites'))).toBeTruthy()

    fireEvent.click(filter)
    expect(screen.getByText('Baconwraps')).toBeTruthy()
  })
})
