// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { REC_FLASKFILE, REC_KOTTFARSSAS, REC_WRAPS } from '@/api/mock-ids'
import type { FreezerMeal } from '@/features/freezer/meals-api'
import { seedRecipes } from '@/features/recipes/mock-api'
import { tk } from '@/test/tk'
import type { Plan } from './api'
import { boxesToTake, SlotPickerDrawer } from './SlotPickerDrawer'
import type { SlotCandidate } from './slot-picker-api'

const place = vi.fn()
const save = vi.fn()

const box = (
  id: string,
  servings: number,
  details: Partial<FreezerMeal> = {}
): FreezerMeal => ({
  id,
  recipeId: REC_KOTTFARSSAS,
  servings,
  addedOn: '2026-11-01',
  plannedFor: null,
  plannedFrom: null,
  ...details
})

vi.mock('./slot-picker-api', () => ({
  slotCandidatesQueryOptions: () => ({
    queryKey: [
      'candidates'
    ],
    queryFn: async (): Promise<SlotCandidate[]> =>
      [
        REC_KOTTFARSSAS,
        REC_FLASKFILE
      ].map((recipeId) => ({
        recipeId,
        coverage: 'none',
        packs: [],
        brokenRules: []
      }))
  }),
  usePlaceDinner: () => ({
    mutate: place,
    reset: vi.fn(),
    isPending: false,
    isError: false
  })
}))

vi.mock('@/features/freezer/meals-api', () => ({
  freezerMealsQueryOptions: () => ({
    queryKey: [
      'meals'
    ],
    queryFn: async () => [
      {
        recipeId: REC_KOTTFARSSAS,
        meals: [
          box('m-new', 2, {
            addedOn: '2026-12-01'
          }),
          box('m-old', 2),
          // Reserved by another day.
          box('m-taken', 4, {
            plannedFor: '2026-12-16'
          }),
          // Frozen by a dinner after the day.
          box('m-later', 4, {
            plannedFrom: '2026-12-16'
          })
        ]
      }
    ]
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
    mutate: save,
    reset: vi.fn(),
    isPending: false,
    isError: false
  })
}))

afterEach(() => {
  cleanup()
  place.mockReset()
  save.mockReset()
})

const plan: Plan = {
  id: 'plan-1',
  firstDay: '2026-12-14',
  lastDay: '2026-12-15',
  status: 'draft',
  keepLaterDinners: true,
  keepHandAddedDinners: true,
  days: [
    {
      date: '2026-12-14',
      brokenRules: [],
      noSuitableOption: null,
      dinner: {
        recipeId: REC_WRAPS,
        recipeName: 'Recept',
        servings: 4,
        leftoversOf: null,
        fromFreezer: [],
        packs: [],
        side: null,
        extra: null
      }
    },
    {
      date: '2026-12-15',
      brokenRules: [],
      noSuitableOption: null,
      dinner: null
    }
  ]
}

function renderDrawer() {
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
}

describe('SlotPickerDrawer with ready-made boxes', () => {
  it('offers to cook a recipe again or take its boxes', async () => {
    renderDrawer()
    expect(
      await screen.findByText(
        tk('planForms.slotPicker.readyTotal', {
          servings: 4
        })
      )
    ).toBeTruthy()
    fireEvent.click(
      await screen.findByRole('button', {
        name: tk('planForms.slotPicker.takeLabel', {
          servings: 4,
          name: 'Köttfärssås'
        })
      })
    )
    expect(save.mock.calls[0][0]).toEqual({
      input: {
        date: '2026-12-15',
        kind: 'needLeftovers',
        source: {
          from: 'freezer',
          mealIds: [
            'm-old',
            'm-new'
          ]
        },
        note: null
      }
    })
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('planForms.slotPicker.cookLabel', {
          name: 'Köttfärssås'
        })
      })
    )
    expect(place.mock.calls[0][0]).toMatchObject({
      recipeId: REC_KOTTFARSSAS
    })
  })

  it('filters to the recipes with ready-made boxes', async () => {
    renderDrawer()
    const filter = await screen.findByRole('button', {
      name: tk('planForms.slotPicker.readyMadeFilter', {
        recipes: 1
      })
    })
    expect(screen.getByText('Fläskfilé med gräddsås')).toBeTruthy()
    fireEvent.click(filter)
    expect(filter.getAttribute('aria-pressed')).toBe('true')
    expect(screen.queryByText('Fläskfilé med gräddsås')).toBeNull()
    expect(screen.getByText('Köttfärssås')).toBeTruthy()
  })
})

describe('boxesToTake', () => {
  it('takes boxes in the freezer, oldest first, until they are enough', () => {
    const boxes = [
      box('planned', 4, {
        addedOn: '2026-10-01',
        plannedFrom: '2026-12-14'
      }),
      box('new', 2, {
        addedOn: '2026-12-01'
      }),
      box('old', 2)
    ]
    expect(boxesToTake(boxes, 3).map((b) => b.id)).toEqual([
      'old',
      'new'
    ])
    expect(boxesToTake(boxes, 2).map((b) => b.id)).toEqual([
      'old'
    ])
    expect(boxesToTake(boxes, 10).map((b) => b.id)).toEqual([
      'old',
      'new',
      'planned'
    ])
  })
})
