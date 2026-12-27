// @vitest-environment jsdom
// The link in the monthly freezer reminder: /freezer?ingredient=<id> (#393).
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import {
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
  RouterProvider
} from '@tanstack/react-router'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { Route as FreezerRoute } from '@/routes/_authenticated/freezer'
import { serveMockBackend } from '@/test/mock-backend'
import { tk } from '@/test/tk'

vi.mock('@clerk/react', () => ({
  useOrganization: () => ({
    organization: null
  })
}))

const scrollIntoView = vi.fn()

beforeEach(async () => {
  scrollIntoView.mockClear()
  Element.prototype.scrollIntoView = scrollIntoView
})
afterEach(cleanup)

/** The real route, without the signed-in layout around it. */
function open(url: string) {
  const root = createRootRoute()
  const layout = createRoute({
    getParentRoute: () => root,
    id: '_authenticated'
  })
  const freezer = FreezerRoute.update({
    id: '/freezer',
    path: '/freezer',
    getParentRoute: () => layout
  } as never)
  const router = createRouter({
    routeTree: root.addChildren([
      layout.addChildren([
        freezer as never
      ])
    ]),
    history: createMemoryHistory({
      initialEntries: [
        url
      ]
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
      <RouterProvider router={router as never} />
    </QueryClientProvider>
  )
}

const marked = () =>
  screen
    .getAllByRole('listitem')
    .filter((row) => row.getAttribute('aria-current') === 'true')

async function firstIngredient() {
  const api = await serveMockBackend()
  const [group] = (await api.send('GET', '/api/v1/freezer-packs')) as {
    ingredientId: string
  }[]
  const ingredients = (await api.send('GET', '/api/v1/ingredients')) as {
    id: string
    name: string
  }[]
  return {
    id: group.ingredientId,
    name: ingredients.find((i) => i.id === group.ingredientId)?.name ?? ''
  }
}

describe('Frysen opened from the freezer reminder', () => {
  it('marks the ingredient and scrolls to it once', async () => {
    const { id, name } = await firstIngredient()
    open(`/freezer?ingredient=${id}`)
    await waitFor(() => expect(marked()).toHaveLength(1))
    expect(marked()[0].textContent).toContain(name)
    expect(scrollIntoView).toHaveBeenCalledTimes(1)
  })

  it.each([
    '/freezer',
    '/freezer?ingredient=gone',
    '/freezer?ingredient=',
    '/freezer?ingredient=42'
  ])('opens as usual at %s', async (url) => {
    await serveMockBackend()
    open(url)
    expect(
      await screen.findByText(tk('freezer.page.wholePacksTitle'))
    ).toBeTruthy()
    expect(marked()).toHaveLength(0)
    expect(scrollIntoView).not.toHaveBeenCalled()
    expect(screen.queryByRole('alert')).toBeNull()
  })
})
