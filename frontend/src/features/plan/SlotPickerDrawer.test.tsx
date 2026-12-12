// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ING_BACON, ING_FLASKFILE } from '@/api/mock-ids'
import { seedData } from '@/features/ingredients/mock-api'
import { seedRecipes } from '@/features/recipes/mock-api'
import type { Plan } from './api'
import { SlotPickerDrawer } from './SlotPickerDrawer'
import type { SlotCandidate } from './slot-picker-api'

const mutate = vi.fn()

vi.mock('./slot-picker-api', () => ({
  slotCandidatesQueryOptions: (planId: string, date: string) => ({
    queryKey: [
      'candidates',
      planId,
      date
    ],
    queryFn: async (): Promise<SlotCandidate[]> => [
      {
        recipeId: 'rec-kottfarssas',
        brokenRules: []
      },
      {
        recipeId: 'rec-flaskfile',
        brokenRules: [
          {
            rule: 'weekdayTime',
            maxMinutes: 30
          },
          {
            rule: 'recipeGap'
          }
        ]
      },
      {
        recipeId: 'rec-wraps',
        brokenRules: [
          {
            rule: 'specialRecipe',
            tags: [
              'Fest'
            ]
          }
        ]
      }
    ]
  }),
  usePlaceDinner: () => ({
    mutate,
    reset: vi.fn(),
    isPending: false,
    isError: false
  })
}))

afterEach(() => {
  cleanup()
  mutate.mockReset()
})

const plan: Plan = {
  id: 'plan-1',
  firstDay: '2026-12-15',
  lastDay: '2026-12-15',
  status: 'draft',
  days: [
    {
      date: '2026-12-15',
      brokenRules: [],
      dinner: null,
      noSuitableOption: {
        reasons: [
          {
            rule: 'weekdayTime',
            maxMinutes: 30
          },
          {
            rule: 'proteinGap',
            ingredientIds: [
              ING_BACON
            ]
          }
        ]
      }
    }
  ]
}

function renderDrawer(drawerPlan: Plan = plan) {
  const { ingredients, proteinFamilies } = seedData()
  render(
    <QueryClientProvider client={new QueryClient()}>
      <SlotPickerDrawer
        open
        onOpenChange={vi.fn()}
        plan={drawerPlan}
        date="2026-12-15"
        recipes={seedRecipes()}
        ingredients={ingredients}
        proteinFamilies={proteinFamilies}
      />
    </QueryClientProvider>
  )
}

const recipeNames = () =>
  within(
    screen.getByRole('list', {
      name: 'Recept'
    })
  )
    .getAllByRole('button')
    .map((button) => button.textContent)

describe('SlotPickerDrawer (#65)', () => {
  it('says why the planner left the day empty', async () => {
    renderDrawer()
    const box = screen.getByRole('region', {
      name: 'Därför blev dagen tom'
    })
    expect(
      within(box)
        .getAllByRole('listitem')
        .map((item) => item.textContent)
    ).toEqual([
      'Max 30 min på tisdagar',
      'Samma protein nyligen: bacon'
    ])
    await screen.findByRole('list', {
      name: 'Recept'
    })
  })

  it('has no reasons box on a day without the flag', async () => {
    renderDrawer({
      ...plan,
      days: [
        {
          ...plan.days[0],
          noSuitableOption: null
        }
      ]
    })
    await screen.findByRole('list', {
      name: 'Recept'
    })
    expect(screen.queryByText('Därför blev dagen tom')).toBeNull()
  })

  it('lists the recipes in order with the rules each would break', async () => {
    renderDrawer()
    await screen.findByRole('list', {
      name: 'Recept'
    })
    const [kottfarssas, flaskfile, wraps] = recipeNames()
    expect(kottfarssas).toContain('Köttfärssås')
    expect(kottfarssas).toContain('Bryter inga regler')
    expect(flaskfile).toContain('Fläskfilé med gräddsås')
    expect(flaskfile).toContain('Max 30 min på tisdagar')
    expect(flaskfile).toContain('Samma recept nyligen')
    expect(wraps).toContain('Specialrecept (Fest)')
  })

  it('filters by name and by protein, and places the picked recipe', async () => {
    renderDrawer()
    await screen.findByRole('list', {
      name: 'Recept'
    })
    fireEvent.change(screen.getByLabelText('Protein'), {
      target: {
        value: ING_FLASKFILE
      }
    })
    expect(recipeNames()).toHaveLength(1)
    fireEvent.change(screen.getByLabelText('Protein'), {
      target: {
        value: ''
      }
    })
    fireEvent.change(screen.getByLabelText('Sök'), {
      target: {
        value: 'wrap'
      }
    })
    expect(recipeNames()).toHaveLength(1)
    fireEvent.click(
      screen.getByRole('button', {
        name: /Baconwraps/
      })
    )
    expect(mutate).toHaveBeenCalledWith(
      {
        plan,
        date: '2026-12-15',
        recipeId: 'rec-wraps'
      },
      expect.anything()
    )
  })
})
