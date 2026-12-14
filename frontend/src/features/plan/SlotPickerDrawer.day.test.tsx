// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { REC_KOTTFARSSAS } from '@/api/mock-ids'
import { seedData } from '@/features/ingredients/mock-api'
import { seedRecipes } from '@/features/recipes/mock-api'
import { tk } from '@/test/tk'
import { eventKindLabel } from './events'
import type { PlanEvent } from './events-api'
import { SlotPickerDrawer } from './SlotPickerDrawer'

const mutate = vi.fn()
let events: PlanEvent[] = []

vi.mock('./days-api', () => ({
  dayCandidatesQueryOptions: (date: string) => ({
    queryKey: [
      'day-candidates',
      date
    ],
    queryFn: async () => [
      {
        recipeId: REC_KOTTFARSSAS,
        coverage: 'none',
        packs: [],
        brokenRules: []
      }
    ]
  }),
  usePlaceDayDinner: () => ({
    mutate,
    reset: vi.fn(),
    isPending: false,
    isError: false
  })
}))

vi.mock('./events-api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./events-api')>()),
  eventsQueryOptions: () => ({
    queryKey: [
      'events'
    ],
    queryFn: async () => events
  })
}))

afterEach(() => {
  cleanup()
  mutate.mockReset()
  events = []
})

function renderDay() {
  const { ingredients, proteinFamilies } = seedData()
  render(
    <QueryClientProvider client={new QueryClient()}>
      <SlotPickerDrawer
        open
        onOpenChange={vi.fn()}
        days={[]}
        date="2026-12-15"
        recipes={seedRecipes()}
        ingredients={ingredients}
        proteinFamilies={proteinFamilies}
      />
    </QueryClientProvider>
  )
}

describe('SlotPickerDrawer on a day outside a plan (#136)', () => {
  it('lets a recipe be picked on an ordinary day', async () => {
    renderDay()
    const list = await screen.findByRole('list', {
      name: tk('planForms.slotPicker.listLabel')
    })
    await waitFor(() =>
      expect((list.querySelector('button') as HTMLButtonElement).disabled).toBe(
        false
      )
    )
    expect(
      screen.queryByText(
        tk('planForms.slotPicker.dayBlocked', {
          kind: eventKindLabel('noDinner')
        })
      )
    ).toBeNull()
  })

  it('says why a no-dinner day takes no dinner, and disables picking', async () => {
    events = [
      {
        id: 'e1',
        date: '2026-12-15',
        kind: 'noDinner',
        note: null
      } as PlanEvent
    ]
    renderDay()
    expect(
      await screen.findByText(
        tk('planForms.slotPicker.dayBlocked', {
          kind: eventKindLabel('noDinner')
        })
      )
    ).toBeTruthy()
    const list = await screen.findByRole('list', {
      name: tk('planForms.slotPicker.listLabel')
    })
    expect((list.querySelector('button') as HTMLButtonElement).disabled).toBe(
      true
    )
  })
})
