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
import { createMockHandler } from '@/features/ingredients/mock-api'
import { createRecipeMockHandler } from './mock-api'
import { RecipePane } from './RecipePane'

// Tested against the provisional mock backends, which also checks that the
// request paths in api.ts match what the mocks serve.
function mockBackend(inUse?: (recipeId: string) => boolean) {
  const handlers = [
    createMockHandler(),
    createRecipeMockHandler(undefined, undefined, {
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
      'portioner'
    )) as HTMLSelectElement
    expect(servings.value).toBe('4')
    expect(await screen.findByText('600 g')).toBeTruthy()
    expect(screen.getByText('300 ml')).toBeTruthy()

    fireEvent.change(servings, {
      target: {
        value: '3'
      }
    })
    expect(screen.getByText('450 g')).toBeTruthy()
    expect(screen.getByText('225 ml')).toBeTruthy()
    expect(screen.getByText('300 g')).toBeTruthy()

    fireEvent.click(
      screen.getByRole('button', {
        name: 'Tillbaka till 4'
      })
    )
    expect(screen.getByText('600 g')).toBeTruthy()
  })

  it('lists the sides, linking a side recipe to its recipe', async () => {
    mockBackend()
    renderPage(REC_FLASKFILE)
    const side = await screen.findByRole('link', {
      name: /^Ugnsrostad broccoli/
    })
    expect(side.getAttribute('href')).toBe(`/recipes/${REC_ROSTAD_BROCCOLI}`)
  })

  it('shows the side tag on a side recipe', async () => {
    mockBackend()
    renderPage(REC_ROSTAD_BROCCOLI)
    expect(await screen.findByTitle('Tillbehör')).toBeTruthy()
    // It has no sides of its own.
    expect(
      screen.queryByRole('heading', {
        name: 'Tillbehör'
      })
    ).toBeNull()
  })

  it('lists the mains a side recipe is a side for, linking to them (#73)', async () => {
    mockBackend()
    renderPage(REC_ROSTAD_BROCCOLI)
    expect(
      await screen.findByRole('heading', {
        name: 'Tillbehör till'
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
    const servings = await screen.findByLabelText('portioner')
    expect(await screen.findByText('4 st')).toBeTruthy()
    fireEvent.change(servings, {
      target: {
        value: '3'
      }
    })
    expect(screen.getByText('6 st')).toBeTruthy()
    fireEvent.change(servings, {
      target: {
        value: '1'
      }
    })
    expect(screen.getByText('2 st')).toBeTruthy()
    expect(screen.getByText('70 g')).toBeTruthy()
  })

  it('asks for edit mode from the pen button', async () => {
    mockBackend()
    const { onEdit } = renderPage(REC_WRAPS)
    fireEvent.click(
      await screen.findByRole('button', {
        name: 'Redigera receptet'
      })
    )
    expect(onEdit).toHaveBeenCalled()
  })

  it('deletes the recipe after confirming, then closes', async () => {
    mockBackend()
    const { onClose } = renderPage(REC_WRAPS)
    fireEvent.click(
      await screen.findByRole('button', {
        name: 'Ta bort receptet'
      })
    )
    fireEvent.click(
      await screen.findByRole('button', {
        name: 'Ta bort'
      })
    )
    await waitFor(() => expect(onClose).toHaveBeenCalled())
  })
  it('explains that ready-made meals in the freezer block a delete (#173)', async () => {
    mockBackend((recipeId) => recipeId === REC_WRAPS)
    const { onClose } = renderPage(REC_WRAPS)
    fireEvent.click(
      await screen.findByRole('button', {
        name: 'Ta bort receptet'
      })
    )
    fireEvent.click(
      await screen.findByRole('button', {
        name: 'Ta bort'
      })
    )
    expect(
      await screen.findByText(
        'Det går inte att ta bort Baconwraps eftersom det finns färdiga portioner av receptet i frysen. Ta ut dem ur frysen först.'
      )
    ).toBeTruthy()
    expect(onClose).not.toHaveBeenCalled()
  })
})
