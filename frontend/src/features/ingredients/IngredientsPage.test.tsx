// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import {
  act,
  cleanup,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
  within
} from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { client } from '@/api/generated/client.gen'
import {
  type Ingredient,
  ingredientsQueryOptions,
  useMoveIngredient
} from './api'
import { IngredientsPage } from './IngredientsPage'
import { createMockHandler, seedData } from './mock-api'

// The page is tested against the provisional mock backend, which also checks
// that the request paths and bodies in api.ts match what the mock serves.
function mockBackend(data = seedData(), fail = false) {
  const handle = createMockHandler(data)
  client.setConfig({
    baseUrl: 'https://api.test',
    fetch: vi.fn<typeof fetch>(async (input) => {
      const request = input as Request
      if (fail && request.method !== 'GET') {
        return Response.json(
          {
            status: 500,
            title: 'Internal Server Error',
            detail: 'Boom'
          },
          {
            status: 500
          }
        )
      }
      return (
        (await handle(request)) ??
        new Response(null, {
          status: 404
        })
      )
    })
  })
  return data
}

function newQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: false
      }
    }
  })
}

function renderPage() {
  return render(
    <QueryClientProvider client={newQueryClient()}>
      <IngredientsPage />
    </QueryClientProvider>
  )
}

/** The row for an ingredient, inside its category's section. */
async function row(category: string, name: string) {
  const section = await screen.findByRole('region', {
    name: category
  })
  return within(section)
    .getAllByRole('listitem')
    .find((item) => within(item).queryByText(name)) as HTMLElement
}

/** Opens an ingredient's kebab menu and picks an item. */
async function pickFromMenu(name: string, item: string) {
  fireEvent.keyDown(
    await screen.findByRole('button', {
      name: `Fler val för ${name}`
    }),
    {
      key: 'Enter'
    }
  )
  fireEvent.click(
    await screen.findByRole('menuitem', {
      name: item
    })
  )
}

afterEach(() => {
  cleanup()
})

describe('IngredientsPage', () => {
  it('lists ingredients under their store category with their details', async () => {
    mockBackend()
    renderPage()

    const bacon = await row('Chark', 'Bacon')
    expect(bacon.textContent).toContain('Färskvara')
    expect(bacon.textContent).toContain('Tina 1 dag innan')
    expect(bacon.textContent).toContain('Hel förpackning · tina 1 dag innan')
    expect((await row('Skafferi', 'Tortillabröd')).textContent).toContain(
      'Lösvikt'
    )
    expect(
      within(bacon).getByRole('button', {
        name: 'Flytta Bacon'
      })
    ).toBeTruthy()
  })

  it('shows a protein with its family emoji and name', async () => {
    mockBackend()
    renderPage()

    const bacon = await row('Chark', 'Bacon')
    expect(bacon.textContent).toContain('Protein: Fläsk')
    expect(bacon.textContent).toContain('Protein · Fläsk')
    expect((await row('Mejeri', 'Grädde')).textContent).not.toContain('Protein')
  })

  it('marks an ingredient as a protein with a new family', async () => {
    const data = mockBackend()
    renderPage()

    await pickFromMenu('Grädde', 'Redigera')
    const drawer = await screen.findByRole('dialog', {
      name: 'Redigera ingrediens'
    })
    fireEvent.click(await within(drawer).findByLabelText('Protein'))
    fireEvent.click(
      within(drawer).getByRole('button', {
        name: 'Ny familj'
      })
    )
    fireEvent.change(within(drawer).getByLabelText(/^Namn på familjen/), {
      target: {
        value: 'Mejeri'
      }
    })
    fireEvent.click(
      within(drawer).getByRole('button', {
        name: 'Ost'
      })
    )
    fireEvent.click(
      within(drawer).getByRole('button', {
        name: 'Lägg till familj'
      })
    )
    await waitFor(() =>
      expect(
        within(drawer).queryByRole('button', {
          name: 'Lägg till familj'
        })
      ).toBeNull()
    )
    fireEvent.click(
      within(drawer).getByRole('button', {
        name: 'Spara'
      })
    )

    await waitFor(async () =>
      expect((await row('Mejeri', 'Grädde')).textContent).toContain(
        'Protein · Mejeri'
      )
    )
    const family = data.proteinFamilies.find((f) => f.name === 'Mejeri')
    expect(family?.emoji).toBe('🧀')
    expect(data.ingredients.find((i) => i.id === 'ing-gradde')).toMatchObject({
      isProtein: true,
      proteinFamilyId: family?.id
    })
  })

  it('filters with the search box', async () => {
    mockBackend()
    renderPage()

    fireEvent.change(await screen.findByLabelText('Sök ingrediens'), {
      target: {
        value: 'grä'
      }
    })

    expect(screen.getByText('Grädde')).toBeTruthy()
    expect(screen.queryByText('Bacon')).toBeNull()
    expect(
      screen.queryByRole('region', {
        name: 'Chark'
      })
    ).toBeNull()
  })

  it('shows an empty state with no ingredients', async () => {
    mockBackend({
      storeCategories: [],
      proteinFamilies: [],
      ingredients: []
    })
    renderPage()

    expect(await screen.findByText('Inga ingredienser än')).toBeTruthy()
  })

  it('edits an ingredient from its menu', async () => {
    const data = mockBackend()
    renderPage()

    await pickFromMenu('Broccoli', 'Redigera')
    const drawer = await screen.findByRole('dialog', {
      name: 'Redigera ingrediens'
    })
    fireEvent.change(await within(drawer).findByLabelText(/^Namn/), {
      target: {
        value: 'Broccolibuketter'
      }
    })
    fireEvent.click(
      within(drawer).getByRole('button', {
        name: 'Spara'
      })
    )

    expect(await screen.findByText('Broccolibuketter')).toBeTruthy()
    expect(data.ingredients.find((i) => i.id === 'ing-broccoli')?.name).toBe(
      'Broccolibuketter'
    )
  })

  it('deletes an ingredient after confirming', async () => {
    const data = mockBackend()
    renderPage()

    await pickFromMenu('Grädde', 'Ta bort')
    const dialog = await screen.findByRole('dialog', {
      name: 'Ta bort Grädde?'
    })
    fireEvent.click(
      within(dialog).getByRole('button', {
        name: 'Ta bort'
      })
    )

    await waitFor(() => expect(screen.queryByText('Grädde')).toBeNull())
    expect(data.ingredients.some((i) => i.id === 'ing-gradde')).toBe(false)
  })
})

describe('useMoveIngredient', () => {
  function setup(fail = false) {
    const data = mockBackend(seedData(), fail)
    const queryClient = newQueryClient()
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    )
    const { result } = renderHook(() => useMoveIngredient(), {
      wrapper
    })
    return {
      data,
      queryClient,
      result
    }
  }

  const tortilla = () =>
    seedData().ingredients.find((i) => i.id === 'ing-tortilla') as Ingredient

  it('moves the ingredient to the new category, keeping its other fields', async () => {
    const { data, queryClient, result } = setup()
    await queryClient.fetchQuery(ingredientsQueryOptions())

    act(() =>
      result.current.mutate({
        ingredient: tortilla(),
        storeCategoryId: 'cat-mejeri'
      })
    )

    // The list shows the move before the save finishes.
    await waitFor(() =>
      expect(
        queryClient
          .getQueryData(ingredientsQueryOptions().queryKey)
          ?.find((i) => i.id === 'ing-tortilla')?.storeCategoryId
      ).toBe('cat-mejeri')
    )
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(data.ingredients.find((i) => i.id === 'ing-tortilla')).toEqual({
      ...tortilla(),
      storeCategoryId: 'cat-mejeri'
    })
  })

  it('puts the ingredient back when the save fails', async () => {
    const { queryClient, result } = setup(true)
    await queryClient.fetchQuery(ingredientsQueryOptions())

    act(() =>
      result.current.mutate({
        ingredient: tortilla(),
        storeCategoryId: 'cat-mejeri'
      })
    )

    await waitFor(() => expect(result.current.isError).toBe(true))
    expect(
      queryClient
        .getQueryData(ingredientsQueryOptions().queryKey)
        ?.find((i) => i.id === 'ing-tortilla')?.storeCategoryId
    ).toBe('cat-skafferi')
  })
})
