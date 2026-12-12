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
import {
  ING_BACON,
  ING_FLASKFILE,
  ING_NOTFARS,
  ING_TORTILLA,
  PACK_NOTFARS_1,
  PACK_NOTFARS_2,
  PACK_TORTILLA_1,
  REC_FLASKFILE,
  REC_KOTTFARSSAS,
  REC_WRAPS
} from '@/api/mock-ids'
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
        recipeId: REC_KOTTFARSSAS,
        coverage: 'full',
        packs: [
          {
            packId: PACK_NOTFARS_1,
            ingredientId: ING_NOTFARS,
            size: 500,
            amount: 500
          },
          {
            packId: PACK_NOTFARS_2,
            ingredientId: ING_NOTFARS,
            size: 500,
            amount: 500
          }
        ],
        brokenRules: []
      },
      {
        recipeId: REC_FLASKFILE,
        coverage: 'none',
        packs: [],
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
        recipeId: REC_WRAPS,
        coverage: 'partial',
        packs: [
          {
            packId: PACK_TORTILLA_1,
            ingredientId: ING_TORTILLA,
            size: 8,
            amount: 4
          }
        ],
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

  it('shows each recipe’s freezer coverage and packs (#69)', async () => {
    renderDrawer()
    await screen.findByRole('list', {
      name: 'Recept'
    })
    const [kottfarssas, flaskfile, wraps] = recipeNames()
    expect(kottfarssas).toContain('Allt i frysen')
    expect(kottfarssas).toContain('2 × Nötfärs 500 g')
    expect(flaskfile).not.toContain('i frysen')
    expect(wraps).toContain('Delvis i frysen')
    expect(wraps).toContain('Tortillabröd 4 av 8 st')
  })

  it('keeps only proteins with an unclaimed pack under I frysen (#69)', async () => {
    renderDrawer()
    await screen.findByRole('list', {
      name: 'Recept'
    })
    fireEvent.change(screen.getByLabelText('Protein'), {
      target: {
        value: 'unclaimed'
      }
    })
    // Baconwraps uses a tortilla pack, but its protein isn't in the freezer.
    expect(recipeNames()).toEqual([
      expect.stringContaining('Köttfärssås')
    ])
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
        recipeId: REC_WRAPS
      },
      expect.anything()
    )
  })
})
