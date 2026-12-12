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
  CAT_CHARK,
  CAT_MEJERI,
  CAT_SKAFFERI,
  ING_BROCCOLI,
  ING_GRADDE,
  ING_TORTILLA
} from '@/api/mock-ids'
import {
  type Ingredient,
  ingredientsQueryOptions,
  useMoveIngredient
} from './api'
import { IngredientsPage } from './IngredientsPage'
import { createMockHandler, seedData } from './mock-api'

// The page is tested against the provisional mock backend, which also checks
// that the request paths and bodies in api.ts match what the mock serves.
function mockBackend(
  data = seedData(),
  fail = false,
  inUse?: (ingredientId: string) => boolean
) {
  const handle = createMockHandler(data, {
    inUse
  })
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
    expect(data.ingredients.find((i) => i.id === ING_GRADDE)).toMatchObject({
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
    expect(data.ingredients.find((i) => i.id === ING_BROCCOLI)?.name).toBe(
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
    expect(data.ingredients.some((i) => i.id === ING_GRADDE)).toBe(false)
  })

  it('explains that an ingredient in use cannot be deleted', async () => {
    const data = mockBackend(seedData(), false, (id) => id === ING_GRADDE)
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

    expect(
      await within(dialog).findByText(
        'Det går inte att ta bort Grädde eftersom den används, till exempel i ett recept eller i frysen.'
      )
    ).toBeTruthy()
    expect(data.ingredients.some((i) => i.id === ING_GRADDE)).toBe(true)
  })

  it('says the name is taken when the API answers 409', async () => {
    const data = mockBackend()
    renderPage()
    expect(await screen.findByText('Grädde')).toBeTruthy()
    // Another member adds it after the list was loaded.
    data.ingredients.push({
      ...data.ingredients[0],
      id: crypto.randomUUID(),
      name: 'Gräddfil'
    })

    await pickFromMenu('Grädde', 'Redigera')
    const drawer = await screen.findByRole('dialog', {
      name: 'Redigera ingrediens'
    })
    fireEvent.change(await within(drawer).findByLabelText(/^Namn/), {
      target: {
        value: 'gräddfil'
      }
    })
    fireEvent.click(
      within(drawer).getByRole('button', {
        name: 'Spara'
      })
    )

    expect(
      await within(drawer).findByText(
        'Det finns redan en ingrediens som heter gräddfil. Välj ett annat namn.'
      )
    ).toBeTruthy()
    expect(data.ingredients.find((i) => i.id === ING_GRADDE)?.name).toBe(
      'Grädde'
    )
  })
  it('renames a store category, and its ingredients show the new name', async () => {
    const data = mockBackend()
    renderPage()

    fireEvent.click(
      await screen.findByRole('button', {
        name: 'Byt namn på Chark'
      })
    )
    const drawer = await screen.findByRole('dialog', {
      name: 'Byt namn på kategori'
    })
    fireEvent.change(within(drawer).getByLabelText(/^Namn/), {
      target: {
        value: '  Kött och chark '
      }
    })
    fireEvent.click(
      within(drawer).getByRole('button', {
        name: 'Spara'
      })
    )

    expect(await row('Kött och chark', 'Bacon')).toBeTruthy()
    expect(
      screen.queryByRole('region', {
        name: 'Chark'
      })
    ).toBeNull()
    expect(data.storeCategories.find((c) => c.id === CAT_CHARK)?.name).toBe(
      'Kött och chark'
    )
  })

  it('has no rename for ingredients without a category', async () => {
    const data = mockBackend()
    data.ingredients[0].storeCategoryId = crypto.randomUUID()
    renderPage()

    expect(
      await screen.findByRole('region', {
        name: 'Utan kategori'
      })
    ).toBeTruthy()
    expect(
      screen.queryByRole('button', {
        name: 'Byt namn på Utan kategori'
      })
    ).toBeNull()
  })

  it('catches a duplicate category name before saving, but allows a change of case', async () => {
    const data = mockBackend()
    renderPage()

    fireEvent.click(
      await screen.findByRole('button', {
        name: 'Byt namn på Chark'
      })
    )
    const drawer = await screen.findByRole('dialog', {
      name: 'Byt namn på kategori'
    })
    const name = within(drawer).getByLabelText(/^Namn/)
    fireEvent.change(name, {
      target: {
        value: 'mejeri'
      }
    })
    expect(
      await within(drawer).findByText(
        'Det finns redan en kategori som heter mejeri. Välj ett annat namn.'
      )
    ).toBeTruthy()
    expect(
      (
        within(drawer).getByRole('button', {
          name: 'Spara'
        }) as HTMLButtonElement
      ).disabled
    ).toBe(true)

    fireEvent.change(name, {
      target: {
        value: 'CHARK'
      }
    })
    fireEvent.click(
      within(drawer).getByRole('button', {
        name: 'Spara'
      })
    )
    await waitFor(() =>
      expect(data.storeCategories.find((c) => c.id === CAT_CHARK)?.name).toBe(
        'CHARK'
      )
    )
  })

  it('says the category name is taken when the API answers 409', async () => {
    const data = mockBackend()
    renderPage()
    expect(await screen.findByText('Bacon')).toBeTruthy()
    // Another member adds it after the list was loaded.
    data.storeCategories.push({
      id: crypto.randomUUID(),
      name: 'Kött'
    })

    fireEvent.click(
      screen.getByRole('button', {
        name: 'Byt namn på Chark'
      })
    )
    const drawer = await screen.findByRole('dialog', {
      name: 'Byt namn på kategori'
    })
    fireEvent.change(within(drawer).getByLabelText(/^Namn/), {
      target: {
        value: 'kött'
      }
    })
    fireEvent.click(
      within(drawer).getByRole('button', {
        name: 'Spara'
      })
    )

    expect(
      await within(drawer).findByText(
        'Det finns redan en kategori som heter kött. Välj ett annat namn.'
      )
    ).toBeTruthy()
    expect(data.storeCategories.find((c) => c.id === CAT_CHARK)?.name).toBe(
      'Chark'
    )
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
    seedData().ingredients.find((i) => i.id === ING_TORTILLA) as Ingredient

  it('moves the ingredient to the new category, keeping its other fields', async () => {
    const { data, queryClient, result } = setup()
    await queryClient.fetchQuery(ingredientsQueryOptions())

    act(() =>
      result.current.mutate({
        ingredient: tortilla(),
        storeCategoryId: CAT_MEJERI
      })
    )

    // The list shows the move before the save finishes.
    await waitFor(() =>
      expect(
        queryClient
          .getQueryData(ingredientsQueryOptions().queryKey)
          ?.find((i) => i.id === ING_TORTILLA)?.storeCategoryId
      ).toBe(CAT_MEJERI)
    )
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(data.ingredients.find((i) => i.id === ING_TORTILLA)).toEqual({
      ...tortilla(),
      storeCategoryId: CAT_MEJERI
    })
  })

  it('puts the ingredient back when the save fails', async () => {
    const { queryClient, result } = setup(true)
    await queryClient.fetchQuery(ingredientsQueryOptions())

    act(() =>
      result.current.mutate({
        ingredient: tortilla(),
        storeCategoryId: CAT_MEJERI
      })
    )

    await waitFor(() => expect(result.current.isError).toBe(true))
    expect(
      queryClient
        .getQueryData(ingredientsQueryOptions().queryKey)
        ?.find((i) => i.id === ING_TORTILLA)?.storeCategoryId
    ).toBe(CAT_SKAFFERI)
  })
})
