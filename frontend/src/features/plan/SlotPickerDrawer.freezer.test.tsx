// @vitest-environment jsdom

import { QueryClientProvider } from '@tanstack/react-query'
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor
} from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { REC_FLASKFILE, REC_KOTTFARSSAS, REC_WRAPS } from '@/api/mock-ids'
import type { FreezerMeal } from '@/features/freezer/meals-api'
import { seedRecipes } from '@/features/recipes/mock-api'
import { createQueryClient } from '@/integrations/tanstack-query/root-provider'
import { serveMockBackend } from '@/test/mock-backend'
import { tk } from '@/test/tk'
import type { Plan } from './api'
import type { SlotCandidate } from './days-api'
import { boxesToTake, SlotPickerDrawer } from './SlotPickerDrawer'

/** The changes the drawer sent, with their bodies. */
let sent: {
  request: string
  body: unknown
}[] = []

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

const CANDIDATES: SlotCandidate[] = [
  REC_KOTTFARSSAS,
  REC_FLASKFILE
].map((recipeId) => ({
  recipeId,
  coverage: 'none',
  packs: [],
  brokenRules: []
}))

const MEALS = [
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

beforeEach(async () => {
  sent = []
  // The day's candidates and the freezer's boxes as above, no events, and
  // changes are saved; the rest is the mock's.
  await serveMockBackend({
    intercept: async (request) => {
      const { pathname } = new URL(request.url)
      if (request.method === 'GET') {
        if (pathname.endsWith('/candidates')) return Response.json(CANDIDATES)
        if (pathname === '/api/v1/freezer-meals') return Response.json(MEALS)
        if (pathname === '/api/v1/events') return Response.json([])
        return undefined
      }
      const body = await request.clone().json()
      sent.push({
        request: `${request.method} ${pathname}`,
        body
      })
      return Response.json({
        ...plan,
        ...body,
        id: 'saved',
        unusedBought: null
      })
    }
  })
})

afterEach(cleanup)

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
      swapDates: [],
      noSuitableOption: null,
      dinner: {
        recipeId: REC_WRAPS,
        recipeName: 'Recept',
        servings: 4,
        leftoversOf: null,
        fromFreezer: [],
        packs: [],
        sides: [],
        extra: null
      }
    },
    {
      date: '2026-12-15',
      brokenRules: [],
      swapDates: [],
      noSuitableOption: null,
      dinner: null
    }
  ]
}

function renderDrawer() {
  render(
    <QueryClientProvider client={createQueryClient()}>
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
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]).toEqual({
      request: 'POST /api/v1/events',
      body: {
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
    await waitFor(() => expect(sent).toHaveLength(2))
    expect(sent[1]).toEqual({
      request: 'PUT /api/v1/plans/plan-1/days/2026-12-15/dinner',
      body: {
        recipeId: REC_KOTTFARSSAS
      }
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
