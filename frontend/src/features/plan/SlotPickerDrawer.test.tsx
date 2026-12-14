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
import { tk } from '@/test/tk'
import type { Plan } from './api'
import { coverageLabel, plannedPackLines } from './freezer-packs'
import { SlotPickerDrawer } from './SlotPickerDrawer'
import type { SlotCandidate } from './slot-picker-api'
import { candidateRuleLabel, noSuitableOptionLines } from './slot-rules'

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
            deducted: false,
            packId: PACK_NOTFARS_1,
            ingredientId: ING_NOTFARS,
            size: 500,
            amount: 500
          },
          {
            deducted: false,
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
            deducted: false,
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

const DATE = '2026-12-15'

const plan: Plan = {
  id: 'plan-1',
  firstDay: '2026-12-15',
  lastDay: '2026-12-15',
  status: 'draft',
  keepLaterDinners: true,
  keepHandAddedDinners: true,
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
      name: tk('planForms.slotPicker.listLabel')
    })
  )
    .getAllByRole('button')
    .map((button) => button.textContent)

describe('SlotPickerDrawer (#65)', () => {
  it('says why the planner left the day empty', async () => {
    renderDrawer()
    const box = screen.getByRole('region', {
      name: tk('planForms.slotPicker.reasonsTitle')
    })
    expect(
      within(box)
        .getAllByRole('listitem')
        .map((item) => item.textContent)
    ).toEqual(
      noSuitableOptionLines(
        {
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
        },
        DATE,
        seedData()
      )
    )
    await screen.findByRole('list', {
      name: tk('planForms.slotPicker.listLabel')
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
      name: tk('planForms.slotPicker.listLabel')
    })
    expect(
      screen.queryByText(tk('planForms.slotPicker.reasonsTitle'))
    ).toBeNull()
  })

  it('lists the recipes in order with the rules each would break', async () => {
    renderDrawer()
    await screen.findByRole('list', {
      name: tk('planForms.slotPicker.listLabel')
    })
    const [kottfarssas, flaskfile, wraps] = recipeNames()
    expect(kottfarssas).toContain('Köttfärssås')
    expect(kottfarssas).toContain(tk('planForms.slotPicker.breaksNone'))
    expect(flaskfile).toContain('Fläskfilé med gräddsås')
    expect(flaskfile).toContain(
      candidateRuleLabel(
        {
          rule: 'weekdayTime',
          maxMinutes: 30
        },
        DATE,
        seedData()
      )
    )
    expect(flaskfile).toContain(
      candidateRuleLabel(
        {
          rule: 'recipeGap'
        },
        DATE,
        seedData()
      )
    )
    expect(wraps).toContain(
      candidateRuleLabel(
        {
          rule: 'specialRecipe',
          tags: [
            'Fest'
          ]
        },
        DATE,
        seedData()
      )
    )
  })

  it('shows each recipe’s freezer coverage and packs (#69)', async () => {
    renderDrawer()
    await screen.findByRole('list', {
      name: tk('planForms.slotPicker.listLabel')
    })
    const [kottfarssas, flaskfile, wraps] = recipeNames()
    expect(kottfarssas).toContain(coverageLabel('full'))
    expect(kottfarssas).toContain(
      plannedPackLines(
        [
          PACK_NOTFARS_1,
          PACK_NOTFARS_2
        ].map((packId) => ({
          deducted: false,
          packId,
          ingredientId: ING_NOTFARS,
          size: 500,
          amount: 500
        })),
        seedData().ingredients
      )[0]
    )
    expect(flaskfile).not.toContain(coverageLabel('full'))
    expect(flaskfile).not.toContain(coverageLabel('partial'))
    expect(wraps).toContain(coverageLabel('partial'))
    expect(wraps).toContain(
      plannedPackLines(
        [
          {
            deducted: false,
            packId: PACK_TORTILLA_1,
            ingredientId: ING_TORTILLA,
            size: 8,
            amount: 4
          }
        ],
        seedData().ingredients
      )[0]
    )
  })

  it('keeps only proteins with an unclaimed pack under I frysen (#69)', async () => {
    renderDrawer()
    await screen.findByRole('list', {
      name: tk('planForms.slotPicker.listLabel')
    })
    fireEvent.change(
      screen.getByLabelText(tk('planForms.slotPicker.proteinLabel')),
      {
        target: {
          value: 'unclaimed'
        }
      }
    )
    // Baconwraps uses a tortilla pack, but its protein isn't in the freezer.
    expect(recipeNames()).toEqual([
      expect.stringContaining('Köttfärssås')
    ])
  })

  it('filters by name and by protein, and places the picked recipe', async () => {
    renderDrawer()
    await screen.findByRole('list', {
      name: tk('planForms.slotPicker.listLabel')
    })
    fireEvent.change(
      screen.getByLabelText(tk('planForms.slotPicker.proteinLabel')),
      {
        target: {
          value: ING_FLASKFILE
        }
      }
    )
    expect(recipeNames()).toHaveLength(1)
    fireEvent.change(
      screen.getByLabelText(tk('planForms.slotPicker.proteinLabel')),
      {
        target: {
          value: ''
        }
      }
    )
    fireEvent.change(
      screen.getByLabelText(tk('planForms.slotPicker.searchLabel')),
      {
        target: {
          value: 'wrap'
        }
      }
    )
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
