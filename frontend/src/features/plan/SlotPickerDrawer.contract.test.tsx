// @vitest-environment jsdom

// Regression test for #220: the live API's candidates have only `recipeId`
// and `brokenRules` (no `coverage`, no `packs` until #68), and the picker
// crashed with "e is not iterable".
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { REC_FLASKFILE, REC_KOTTFARSSAS } from '@/api/mock-ids'
import { seedRecipes } from '@/features/recipes/mock-api'
import { tk } from '@/test/tk'
import type { Plan } from './api'
import { SlotPickerDrawer } from './SlotPickerDrawer'

vi.mock('./slot-picker-api', () => ({
  slotCandidatesQueryOptions: () => ({
    queryKey: [
      'candidates'
    ],
    // Exactly the contract's shape: no `coverage`, no `packs`.
    queryFn: async () => [
      {
        recipeId: REC_KOTTFARSSAS,
        brokenRules: []
      },
      {
        recipeId: REC_FLASKFILE,
        brokenRules: [
          {
            rule: 'weekdayTime',
            maxMinutes: 20
          }
        ]
      }
    ]
  }),
  usePlaceDinner: () => ({
    mutate: vi.fn(),
    reset: vi.fn(),
    isPending: false,
    isError: false
  })
}))

vi.mock('./events-api', () => ({
  eventsQueryOptions: () => ({
    queryKey: [
      'events'
    ],
    queryFn: async () => []
  }),
  useSaveEvent: () => ({
    mutate: vi.fn(),
    reset: vi.fn(),
    isPending: false,
    isError: false
  })
}))

afterEach(cleanup)

const plan: Plan = {
  id: 'plan-1',
  firstDay: '2026-12-14',
  lastDay: '2026-12-15',
  status: 'draft',
  keepLaterDinners: true,
  days: [
    {
      date: '2026-12-14',
      brokenRules: [],
      noSuitableOption: null,
      dinner: null
    },
    {
      date: '2026-12-15',
      brokenRules: [],
      noSuitableOption: null,
      dinner: null
    }
  ]
}

describe('SlotPickerDrawer with candidates that have no coverage or packs', () => {
  it('lists them and filters on "in the freezer" without crashing', async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <SlotPickerDrawer
          open
          onOpenChange={vi.fn()}
          plan={plan}
          date="2026-12-15"
          recipes={seedRecipes()}
        />
      </QueryClientProvider>
    )
    expect(await screen.findByText('Köttfärssås')).toBeTruthy()
    expect(screen.getByText('Fläskfilé med gräddsås')).toBeTruthy()
    fireEvent.change(
      screen.getByRole('combobox', {
        name: tk('planForms.slotPicker.proteinLabel')
      }),
      {
        target: {
          value: 'unclaimed'
        }
      }
    )
    // No packs, so no recipe is covered by the freezer.
    expect(screen.queryByText('Köttfärssås')).toBeNull()
  })
})
