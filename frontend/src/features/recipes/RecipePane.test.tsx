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
  waitFor
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { client } from '@/api/generated/client.gen'
import { REC_FLASKFILE, REC_ROSTAD_BROCCOLI, REC_WRAPS } from '@/api/mock-ids'
import { unitShort } from '@/features/ingredients/labels'
import { createMockHandler } from '@/features/ingredients/mock-api'
import { tk } from '@/test/tk'
import { createRecipeMockHandler, seedRecipes } from './mock-api'
import { RecipePane } from './RecipePane'

// Tested against the provisional mock backends, which also checks that the
// request paths in api.ts match what the mocks serve.
function mockBackend(
  inUse?: (recipeId: string) => boolean,
  recipes = seedRecipes()
) {
  const handlers = [
    createMockHandler(),
    createRecipeMockHandler(recipes, undefined, {
      inUse
    })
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
}

function renderPage(recipeId: string) {
  const callbacks = {
    onEdit: vi.fn(),
    onStopEditing: vi.fn(),
    onClose: vi.fn()
  }
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false
      }
    }
  })
  // A router, for the links to side recipes.
  const router = createRouter({
    routeTree: createRootRoute({
      component: () => (
        <RecipePane
          recipeId={recipeId}
          editing={false}
          {...callbacks}
        />
      )
    }),
    history: createMemoryHistory()
  })
  render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  )
  return callbacks
}

afterEach(() => {
  cleanup()
})

describe('RecipePane', () => {
  it('rescales every amount when the servings change', async () => {
    mockBackend()
    renderPage(REC_FLASKFILE)

    const servings = (await screen.findByLabelText(
      tk('recipes.view.servingsLabel')
    )) as HTMLSelectElement
    expect(servings.value).toBe('4')
    expect(await screen.findByText(`600 ${unitShort('g')}`)).toBeTruthy()
    expect(screen.getByText(`300 ${unitShort('ml')}`)).toBeTruthy()

    fireEvent.change(servings, {
      target: {
        value: '3'
      }
    })
    expect(screen.getByText(`450 ${unitShort('g')}`)).toBeTruthy()
    expect(screen.getByText(`225 ${unitShort('ml')}`)).toBeTruthy()
    expect(screen.getByText(`300 ${unitShort('g')}`)).toBeTruthy()

    fireEvent.click(
      screen.getByRole('button', {
        name: tk('recipes.view.backToServings', {
          servings: 4
        })
      })
    )
    expect(screen.getByText(`600 ${unitShort('g')}`)).toBeTruthy()
  })

  it('lists the sides, linking a side recipe to its recipe', async () => {
    mockBackend()
    renderPage(REC_FLASKFILE)
    const side = await screen.findByRole('link', {
      name: /^Ugnsrostad broccoli/
    })
    expect(side.getAttribute('href')).toBe(`/recipes/${REC_ROSTAD_BROCCOLI}`)
    // It follows the servings being viewed, and the empty Tillval is left out.
    fireEvent.change(
      screen.getByRole('combobox', {
        name: tk('recipes.view.servingsLabel')
      }),
      {
        target: {
          value: '6'
        }
      }
    )
    expect(
      screen.getByText(
        tk('recipes.sideServings', {
          servings: '6'
        })
      )
    ).toBeTruthy()
    expect(
      screen.queryByRole('heading', {
        name: tk('recipes.view.variedSides')
      })
    ).toBeNull()
  })

  it('shows the side tag on a side recipe', async () => {
    mockBackend()
    renderPage(REC_ROSTAD_BROCCOLI)
    expect(await screen.findByTitle(tk('recipes.tags.side'))).toBeTruthy()
    // It has no sides of its own.
    expect(
      screen.queryByRole('heading', {
        name: tk('recipes.view.sides')
      })
    ).toBeNull()
  })

  it('lists the mains a side recipe is a side for, linking to them (#73)', async () => {
    mockBackend()
    renderPage(REC_ROSTAD_BROCCOLI)
    expect(
      await screen.findByRole('heading', {
        name: tk('recipes.view.sideFor')
      })
    ).toBeTruthy()
    const main = screen.getByRole('link', {
      name: 'Fläskfilé med gräddsås'
    })
    expect(main.getAttribute('href')).toBe(`/recipes/${REC_FLASKFILE}`)
  })

  it('rounds pieces to halves', async () => {
    mockBackend()
    renderPage(REC_WRAPS)
    const servings = await screen.findByLabelText(
      tk('recipes.view.servingsLabel')
    )
    expect(await screen.findByText(`4 ${unitShort('pieces')}`)).toBeTruthy()
    fireEvent.change(servings, {
      target: {
        value: '3'
      }
    })
    expect(screen.getByText(`6 ${unitShort('pieces')}`)).toBeTruthy()
    fireEvent.change(servings, {
      target: {
        value: '1'
      }
    })
    expect(screen.getByText(`2 ${unitShort('pieces')}`)).toBeTruthy()
    expect(screen.getByText(`70 ${unitShort('g')}`)).toBeTruthy()
  })

  it('asks for edit mode from the pen button', async () => {
    mockBackend()
    const { onEdit } = renderPage(REC_WRAPS)
    fireEvent.click(
      await screen.findByRole('button', {
        name: tk('recipes.pane.editRecipe')
      })
    )
    expect(onEdit).toHaveBeenCalled()
  })

  it('deletes the recipe after confirming, then closes', async () => {
    mockBackend()
    const { onClose } = renderPage(REC_WRAPS)
    fireEvent.click(
      await screen.findByRole('button', {
        name: tk('recipes.pane.removeRecipe')
      })
    )
    fireEvent.click(
      await screen.findByRole('button', {
        name: tk('common.remove')
      })
    )
    await waitFor(() => expect(onClose).toHaveBeenCalled())
  })
  it('explains that ready-made meals in the freezer block a delete (#173)', async () => {
    mockBackend((recipeId) => recipeId === REC_WRAPS)
    const { onClose } = renderPage(REC_WRAPS)
    fireEvent.click(
      await screen.findByRole('button', {
        name: tk('recipes.pane.removeRecipe')
      })
    )
    fireEvent.click(
      await screen.findByRole('button', {
        name: tk('common.remove')
      })
    )
    expect(
      await screen.findByText(
        tk('recipes.errors.deleteInUse', {
          name: 'Baconwraps'
        })
      )
    ).toBeTruthy()
    expect(onClose).not.toHaveBeenCalled()
  })

  it('hearts and un-hearts the recipe, and saves it', async () => {
    const recipes = seedRecipes()
    mockBackend(undefined, recipes)
    renderPage(REC_WRAPS)
    const saved = () => recipes.find((r) => r.id === REC_WRAPS)?.favourite
    const heart = await screen.findByRole('button', {
      name: tk('recipes.pane.favourite')
    })
    expect(heart.getAttribute('aria-pressed')).toBe('false')
    fireEvent.click(heart)
    await waitFor(() => expect(saved()).toBe(true))
    await waitFor(() => {
      expect(heart.getAttribute('aria-pressed')).toBe('true')
      expect(heart.getAttribute('aria-disabled')).toBe('false')
    })
    fireEvent.click(heart)
    await waitFor(() => expect(saved()).toBe(false))
    await waitFor(() =>
      expect(heart.getAttribute('aria-pressed')).toBe('false')
    )
  })

  it('goes back and says so when the heart could not be saved', async () => {
    const recipes = seedRecipes()
    mockBackend(undefined, recipes)
    renderPage(REC_WRAPS)
    const heart = await screen.findByRole('button', {
      name: tk('recipes.pane.favourite')
    })
    // Another member removed it meanwhile.
    recipes.splice(0)
    fireEvent.click(heart)
    expect(
      await screen.findByText(tk('recipes.pane.favouriteFailed'))
    ).toBeTruthy()
    expect(heart.getAttribute('aria-pressed')).toBe('false')
  })
})
