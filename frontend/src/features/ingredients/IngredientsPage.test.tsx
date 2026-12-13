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
import { tk } from '@/test/tk'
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
      name: tk('ingredients.page.moreActions', {
        name
      })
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
    expect(bacon.textContent).not.toContain(tk('ingredients.details.fresh'))
    expect((await row('Mejeri', 'Grädde')).textContent).toContain(
      tk('ingredients.details.fresh')
    )
    expect(bacon.textContent).toContain(
      tk('ingredients.thaw.title.daysBefore', {
        count: 1
      })
    )
    expect(bacon.textContent).toContain(
      `${tk('ingredients.freezerModes.wholePack.label')} · ${tk(
        'ingredients.thaw.phrase.daysBefore',
        {
          count: 1
        }
      )}`
    )
    expect((await row('Skafferi', 'Tortillabröd')).textContent).toContain(
      tk('ingredients.freezerModes.loose.label')
    )
    expect(
      within(bacon).getByRole('button', {
        name: tk('ingredients.page.move', {
          name: 'Bacon'
        })
      })
    ).toBeTruthy()
  })

  it('shows a protein with its family emoji and name', async () => {
    mockBackend()
    renderPage()

    const bacon = await row('Chark', 'Bacon')
    expect(bacon.textContent).toContain(
      tk('ingredients.details.proteinTitle', {
        family: 'Fläsk'
      })
    )
    expect(bacon.textContent).toContain(
      tk('ingredients.details.proteinChip', {
        family: 'Fläsk'
      })
    )
    // Every protein key (protein, proteinTitle, proteinChip) starts with this.
    expect((await row('Mejeri', 'Grädde')).textContent).not.toContain(
      tk('ingredients.details.protein')
    )
  })

  it('marks an ingredient as a protein with a new family', async () => {
    const data = mockBackend()
    renderPage()

    await pickFromMenu('Grädde', tk('common.edit'))
    const drawer = await screen.findByRole('dialog', {
      name: tk('ingredients.drawer.titleEdit')
    })
    fireEvent.click(
      await within(drawer).findByLabelText(tk('ingredients.form.protein.label'))
    )
    fireEvent.click(
      within(drawer).getByRole('button', {
        name: tk('ingredients.family.new')
      })
    )
    fireEvent.change(
      within(drawer).getByLabelText(
        new RegExp(`^${tk('ingredients.family.nameLabel')}`)
      ),
      {
        target: {
          value: 'Mejeri'
        }
      }
    )
    fireEvent.click(
      within(drawer).getByRole('button', {
        name: tk('ingredients.family.emojis.cheese')
      })
    )
    fireEvent.click(
      within(drawer).getByRole('button', {
        name: tk('ingredients.family.add')
      })
    )
    await waitFor(() =>
      expect(
        within(drawer).queryByRole('button', {
          name: tk('ingredients.family.add')
        })
      ).toBeNull()
    )
    fireEvent.click(
      within(drawer).getByRole('button', {
        name: tk('common.save')
      })
    )

    await waitFor(async () =>
      expect((await row('Mejeri', 'Grädde')).textContent).toContain(
        tk('ingredients.details.proteinChip', {
          family: 'Mejeri'
        })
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

    fireEvent.change(
      await screen.findByLabelText(tk('ingredients.page.search')),
      {
        target: {
          value: 'grä'
        }
      }
    )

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

    expect(
      await screen.findByText(tk('ingredients.page.emptyTitle'))
    ).toBeTruthy()
  })

  it('edits an ingredient from its menu', async () => {
    const data = mockBackend()
    renderPage()

    await pickFromMenu('Broccoli', tk('common.edit'))
    const drawer = await screen.findByRole('dialog', {
      name: tk('ingredients.drawer.titleEdit')
    })
    fireEvent.change(
      await within(drawer).findByLabelText(
        new RegExp(`^${tk('ingredients.form.name.label')}`)
      ),
      {
        target: {
          value: 'Broccolibuketter'
        }
      }
    )
    fireEvent.click(
      within(drawer).getByRole('button', {
        name: tk('common.save')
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

    await pickFromMenu('Grädde', tk('common.remove'))
    const dialog = await screen.findByRole('dialog', {
      name: tk('ingredients.page.confirmRemove.title', {
        name: 'Grädde'
      })
    })
    fireEvent.click(
      within(dialog).getByRole('button', {
        name: tk('common.remove')
      })
    )

    await waitFor(() => expect(screen.queryByText('Grädde')).toBeNull())
    expect(data.ingredients.some((i) => i.id === ING_GRADDE)).toBe(false)
  })

  it('explains that an ingredient in use cannot be deleted', async () => {
    const data = mockBackend(seedData(), false, (id) => id === ING_GRADDE)
    renderPage()

    await pickFromMenu('Grädde', tk('common.remove'))
    const dialog = await screen.findByRole('dialog', {
      name: tk('ingredients.page.confirmRemove.title', {
        name: 'Grädde'
      })
    })
    fireEvent.click(
      within(dialog).getByRole('button', {
        name: tk('common.remove')
      })
    )

    expect(
      await within(dialog).findByText(
        tk('ingredients.errors.ingredientInUse', {
          name: 'Grädde'
        })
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

    await pickFromMenu('Grädde', tk('common.edit'))
    const drawer = await screen.findByRole('dialog', {
      name: tk('ingredients.drawer.titleEdit')
    })
    fireEvent.change(
      await within(drawer).findByLabelText(
        new RegExp(`^${tk('ingredients.form.name.label')}`)
      ),
      {
        target: {
          value: 'gräddfil'
        }
      }
    )
    fireEvent.click(
      within(drawer).getByRole('button', {
        name: tk('common.save')
      })
    )

    expect(
      await within(drawer).findByText(
        tk('ingredients.errors.duplicateIngredient', {
          name: 'gräddfil'
        })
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
        name: tk('ingredients.page.renameCategory', {
          name: 'Chark'
        })
      })
    )
    const drawer = await screen.findByRole('dialog', {
      name: tk('ingredients.categoryDrawer.title')
    })
    fireEvent.change(
      within(drawer).getByLabelText(
        new RegExp(`^${tk('ingredients.categoryDrawer.nameLabel')}`)
      ),
      {
        target: {
          value: '  Kött och chark '
        }
      }
    )
    fireEvent.click(
      within(drawer).getByRole('button', {
        name: tk('common.save')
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
        name: tk('ingredients.uncategorised')
      })
    ).toBeTruthy()
    expect(
      screen.queryByRole('button', {
        name: tk('ingredients.page.renameCategory', {
          name: tk('ingredients.uncategorised')
        })
      })
    ).toBeNull()
  })

  it('catches a duplicate category name before saving, but allows a change of case', async () => {
    const data = mockBackend()
    renderPage()

    fireEvent.click(
      await screen.findByRole('button', {
        name: tk('ingredients.page.renameCategory', {
          name: 'Chark'
        })
      })
    )
    const drawer = await screen.findByRole('dialog', {
      name: tk('ingredients.categoryDrawer.title')
    })
    const name = within(drawer).getByLabelText(
      new RegExp(`^${tk('ingredients.categoryDrawer.nameLabel')}`)
    )
    fireEvent.change(name, {
      target: {
        value: 'mejeri'
      }
    })
    expect(
      await within(drawer).findByText(
        tk('ingredients.errors.categoryNameTaken', {
          name: 'mejeri'
        })
      )
    ).toBeTruthy()
    expect(
      (
        within(drawer).getByRole('button', {
          name: tk('common.save')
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
        name: tk('common.save')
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
        name: tk('ingredients.page.renameCategory', {
          name: 'Chark'
        })
      })
    )
    const drawer = await screen.findByRole('dialog', {
      name: tk('ingredients.categoryDrawer.title')
    })
    fireEvent.change(
      within(drawer).getByLabelText(
        new RegExp(`^${tk('ingredients.categoryDrawer.nameLabel')}`)
      ),
      {
        target: {
          value: 'kött'
        }
      }
    )
    fireEvent.click(
      within(drawer).getByRole('button', {
        name: tk('common.save')
      })
    )

    expect(
      await within(drawer).findByText(
        tk('ingredients.errors.categoryNameTaken', {
          name: 'kött'
        })
      )
    ).toBeTruthy()
    expect(data.storeCategories.find((c) => c.id === CAT_CHARK)?.name).toBe(
      'Chark'
    )
  })
})

describe('the mock API', () => {
  it('has no ingredient that is both perishable and freezable, and refuses one', async () => {
    const data = seedData()
    expect(data.ingredients.filter((i) => i.fresh && i.canBeFrozen)).toEqual([])
    const handle = createMockHandler(data)
    const { id, ...bacon } = data.ingredients[0]
    const both = JSON.stringify({
      ...bacon,
      name: 'Kyckling',
      fresh: true,
      canBeFrozen: true
    })

    for (const request of [
      new Request('https://api.test/api/v1/ingredients', {
        method: 'POST',
        body: both
      }),
      new Request(`https://api.test/api/v1/ingredients/${id}`, {
        method: 'PUT',
        body: both
      })
    ]) {
      const response = (await handle(request)) as Response
      expect(response.status).toBe(422)
      expect((await response.json()).code).toBe('freshAndFreezable')
    }
    expect(data.ingredients).toHaveLength(seedData().ingredients.length)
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
