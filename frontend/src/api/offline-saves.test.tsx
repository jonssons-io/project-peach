// @vitest-environment jsdom
// Saves made with no signal (#354): one in a queue waits on the phone, any
// other fails at once, so the screen that made it can say so.
import {
  onlineManager,
  QueryClientProvider,
  useMutation
} from '@tanstack/react-query'
import {
  act,
  cleanup,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor
} from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { registerChangeQueues, useAddChange } from '@/api/change-queue'
import { client } from '@/api/generated/client.gen'
import { useSaveFreezerPack } from '@/features/freezer/api'
import { useSaveFreezerMeal } from '@/features/freezer/meals-api'
import { useSaveIngredient } from '@/features/ingredients/api'
import { seedData } from '@/features/ingredients/mock-api'
import { usePlanEdit } from '@/features/plan/edits'
import { recipesQueryOptions, useSaveRecipe } from '@/features/recipes/api'
import { seedRecipes } from '@/features/recipes/mock-api'
import { RecipeEditor } from '@/features/recipes/RecipeEditor'
import { saveSettings } from '@/features/settings/settings'
import { shoppingChanges } from '@/features/shopping/api'
import {
  OFFLINE_CACHE_KEY,
  saveOfflineCacheNow
} from '@/integrations/tanstack-query/persist'
import { createQueryClient } from '@/integrations/tanstack-query/root-provider'
import { tk } from '@/test/tk'

vi.mock('@clerk/react', () => ({
  useOrganization: () => ({
    organization: null
  })
}))

beforeEach(() => {
  client.setConfig({
    baseUrl: 'https://api.test',
    // What a browser's fetch does with no signal.
    fetch: async () => {
      throw new TypeError('Failed to fetch')
    }
  })
  onlineManager.setOnline(false)
})

afterEach(() => {
  cleanup()
  onlineManager.setOnline(true)
  localStorage.clear()
})

function setUp() {
  const queryClient = createQueryClient()
  registerChangeQueues(queryClient, [
    shoppingChanges
  ])
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
  return {
    queryClient,
    wrapper
  }
}

/** The changes that would be kept on the phone if the app closed now. */
function waiting(queryClient: ReturnType<typeof createQueryClient>) {
  saveOfflineCacheNow(queryClient)
  const saved = JSON.parse(localStorage.getItem(OFFLINE_CACHE_KEY) ?? '{}')
  return saved.clientState.mutations.length
}

it('says a recipe wasn’t saved, and keeps what was typed', async () => {
  const { queryClient, wrapper } = setUp()
  const [recipe] = seedRecipes()
  const { ingredients, proteinFamilies } = seedData()
  queryClient.setQueryData(recipesQueryOptions().queryKey, [
    recipe
  ])
  queryClient.setQueryData(
    [
      'ingredients'
    ],
    ingredients
  )
  queryClient.setQueryData(
    [
      'protein-families'
    ],
    proteinFamilies
  )
  const onSaved = vi.fn()
  render(
    <RecipeEditor
      recipe={recipe}
      onCancel={() => undefined}
      onSaved={onSaved}
    />,
    {
      wrapper
    }
  )

  fireEvent.change(screen.getByDisplayValue(recipe.name), {
    target: {
      value: 'Nytt namn'
    }
  })
  fireEvent.click(
    screen.getByRole('button', {
      name: tk('common.save')
    })
  )

  expect((await screen.findByRole('alert')).textContent).toBe(
    tk('offline.notSaved')
  )
  expect(screen.getByDisplayValue('Nytt namn')).toBeTruthy()
  expect(onSaved).not.toHaveBeenCalled()
  expect(waiting(queryClient)).toBe(0)
})

it.each([
  [
    'settings',
    () =>
      useMutation({
        mutationFn: saveSettings
      })
  ],
  [
    'recipe or heart',
    useSaveRecipe
  ],
  [
    'ingredient',
    useSaveIngredient
  ],
  [
    'freezer pack',
    useSaveFreezerPack
  ],
  [
    'freezer meal',
    useSaveFreezerMeal
  ]
])(
  'fails a %s save at once instead of keeping it on the phone',
  async (_name, useSave) => {
    const { queryClient, wrapper } = setUp()
    const save = renderHook(
      () => useSave() as ReturnType<typeof useSaveRecipe>,
      {
        wrapper
      }
    )

    act(() =>
      save.result.current.mutate({
        id: 'id',
        input: {} as never
      })
    )

    await waitFor(() => expect(save.result.current.isError).toBe(true))
    expect(waiting(queryClient)).toBe(0)
  }
)

it('still keeps shopping changes and plan edits until there is a signal', async () => {
  const { queryClient, wrapper } = setUp()
  const add = renderHook(() => useAddChange(shoppingChanges), {
    wrapper
  })
  const edit = renderHook(() => usePlanEdit(), {
    wrapper
  })

  act(() => {
    add.result.current({
      type: 'finish',
      listId: 'list'
    } as never)
    void edit.result.current.run({
      kind: 'clear',
      date: '2026-12-30'
    } as never)
  })

  await waitFor(() => expect(waiting(queryClient)).toBe(2))
})
