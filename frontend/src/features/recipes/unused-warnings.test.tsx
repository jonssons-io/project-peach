// @vitest-environment jsdom
// The warnings about what no recipe uses (#384), on every screen they show.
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
  waitFor,
  within
} from '@testing-library/react'
import type { FunctionComponent } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { FreezerPage } from '@/features/freezer/FreezerPage'
import type { Ingredient, StoreCategory } from '@/features/ingredients/api'
import { IngredientsPage } from '@/features/ingredients/IngredientsPage'
import { type MockBackend, serveMockBackend } from '@/test/mock-backend'
import { tk } from '@/test/tk'
import type { PreferredSide, Recipe, RecipeInput } from './api'
import { RecipesPage } from './RecipesPage'

vi.mock('@clerk/react', () => ({
  useOrganization: () => ({
    organization: null
  })
}))

function show(Page: FunctionComponent) {
  const router = createRouter({
    routeTree: createRootRoute({
      component: Page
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

const addIngredient = async (
  api: MockBackend,
  storeCategoryId: string,
  name: string
) =>
  (await api.send('POST', '/api/v1/ingredients', {
    name,
    baseUnit: 'g',
    storeCategoryId,
    fresh: false,
    canBeFrozen: true,
    freezerMode: 'wholePack',
    thawDaysAhead: null,
    isProtein: false,
    proteinFamilyId: null
  })) as Ingredient

const addRecipe = async (
  api: MockBackend,
  name: string,
  ingredientId: string,
  rest: Partial<RecipeInput> = {}
) =>
  (await api.send('POST', '/api/v1/recipes', {
    name,
    servings: 4,
    cookingMinutes: 20,
    lines: [
      {
        ingredientId,
        amount: 100
      }
    ],
    instructions: null,
    sourceUrl: null,
    leftoverFriendly: false,
    freezable: false,
    isSide: false,
    favourite: false,
    sides: [],
    specialTags: [],
    mainProteinIngredientId: null,
    emoji: null,
    ...rest
  })) as Recipe

const served = (recipeId: string): PreferredSide => ({
  kind: 'recipe',
  recipeId,
  always: true,
  servings: null
})

/**
 * Lax is in no recipe, Vitkål only in Coleslaw, a side no main has, and Korv
 * and Potatis in a main and its side. All four are in the freezer.
 */
async function household(options?: Parameters<typeof serveMockBackend>[0]) {
  const api = await serveMockBackend({
    seed: 'empty',
    ...options
  })
  const category = (await api.send('POST', '/api/v1/store-categories', {
    name: 'Skafferi'
  })) as StoreCategory
  const lax = await addIngredient(api, category.id, 'Lax')
  const vitkal = await addIngredient(api, category.id, 'Vitkål')
  const korv = await addIngredient(api, category.id, 'Korv')
  const potatis = await addIngredient(api, category.id, 'Potatis')
  const coleslaw = await addRecipe(api, 'Coleslaw', vitkal.id, {
    isSide: true
  })
  const mos = await addRecipe(api, 'Mos', potatis.id, {
    isSide: true
  })
  await addRecipe(api, 'Korv med mos', korv.id, {
    sides: [
      served(mos.id)
    ]
  })
  for (const { id } of [
    lax,
    vitkal,
    korv,
    potatis
  ]) {
    await api.send('POST', '/api/v1/freezer-packs', {
      ingredientId: id,
      size: 500
    })
  }
  return {
    api,
    lax,
    coleslaw,
    mos
  }
}

const NO_RECIPE = tk('recipes.unused.ingredient')
const ONLY_COLESLAW = tk('recipes.unused.ingredientInSides', {
  sides: 'Coleslaw'
})

const row = async (name: string) =>
  within((await screen.findByText(name)).closest('li') as HTMLElement)

afterEach(cleanup)

describe('in Frysen', () => {
  it('warns on the ingredients that are never planned, only those', async () => {
    const { coleslaw } = await household()
    show(FreezerPage)
    const lax = await row('Lax')
    expect(
      lax.getByText(NO_RECIPE, {
        exact: false
      })
    ).toBeTruthy()
    expect(
      lax
        .getByRole('link', {
          name: tk('recipes.unused.addRecipe')
        })
        .getAttribute('href')
    ).toBe('/recipes/new')
    const vitkal = await row('Vitkål')
    expect(
      vitkal.getByText(ONLY_COLESLAW, {
        exact: false
      })
    ).toBeTruthy()
    expect(vitkal.getByRole('link').getAttribute('href')).toBe(
      `/recipes/${coleslaw.id}`
    )
    for (const used of [
      'Korv',
      'Potatis'
    ]) {
      expect((await row(used)).queryByText(/recipes\.unused/)).toBeNull()
    }
  })

  it('warns in the form when such an ingredient is chosen, and still saves', async () => {
    const { api, lax } = await household()
    show(FreezerPage)
    fireEvent.click(
      (await row('Korv')).getByRole('button', {
        name: tk('freezer.stashRow.addPack', {
          name: 'korv'
        })
      })
    )
    const form = within(await screen.findByRole('dialog'))
    const select = await form.findByRole('combobox')
    expect(form.queryByText(NO_RECIPE)).toBeNull()
    fireEvent.change(select, {
      target: {
        value: lax.id
      }
    })
    expect(await form.findByText(NO_RECIPE)).toBeTruthy()
    fireEvent.change(form.getAllByRole('textbox')[0], {
      target: {
        value: '400'
      }
    })
    fireEvent.click(
      form.getByRole('button', {
        name: tk('common.save')
      })
    )
    await waitFor(() =>
      expect(api.requests).toContain('POST /api/v1/freezer-packs')
    )
  })
})

describe('in Ingredienser', () => {
  it('warns on the ingredients that are never planned, only those', async () => {
    await household()
    show(IngredientsPage)
    const lax = await row('Lax')
    // Once for each width: with an icon, and as a chip on phones.
    await waitFor(() =>
      expect(
        lax.getAllByText(tk('recipes.unused.ingredientShort'))
      ).toHaveLength(2)
    )
    expect(
      (await row('Vitkål')).getAllByText(
        tk('recipes.unused.ingredientInSidesShort')
      )
    ).toHaveLength(2)
    expect((await row('Korv')).queryByText(/recipes\.unused/)).toBeNull()
    expect((await row('Potatis')).queryByText(/recipes\.unused/)).toBeNull()
  })

  it('says nothing when the recipes could not be fetched', async () => {
    const { api } = await household({
      intercept: (request) =>
        request.url.endsWith('/recipes')
          ? new Response(null, {
              status: 500
            })
          : undefined
    })
    show(IngredientsPage)
    await row('Lax')
    await waitFor(() => expect(api.requests).toContain('GET /api/v1/recipes'))
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(screen.queryByText(/recipes\.unused/)).toBeNull()
  })
})

describe('in Recept', () => {
  it('warns on a side no main has, in the list and in the open recipe', async () => {
    const { coleslaw } = await household()
    show(() => (
      <RecipesPage
        pane={{
          kind: 'recipe',
          recipeId: coleslaw.id,
          editing: false
        }}
      />
    ))
    expect(await screen.findByText(tk('recipes.view.noMains'))).toBeTruthy()
    // Coleslaw's row only, not Mos or the main.
    const warnings = screen.getAllByText(tk('recipes.unused.sideShort'))
    expect(warnings).toHaveLength(1)
    expect(warnings[0].closest('li')?.textContent).toContain('Coleslaw')
  })
})
