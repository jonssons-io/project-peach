// @vitest-environment jsdom
import { QueryClientProvider } from '@tanstack/react-query'
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within
} from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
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
  REC_ROSTAD_BROCCOLI,
  REC_WRAPS
} from '@/api/mock-ids'
import { seedData } from '@/features/ingredients/mock-api'
import { cookingTime } from '@/features/recipes/labels'
import { seedRecipes } from '@/features/recipes/mock-api'
import { createQueryClient } from '@/integrations/tanstack-query/root-provider'
import { type MockBackend, serveMockBackend } from '@/test/mock-backend'
import { tk } from '@/test/tk'
import type { Plan } from './api'
import type { SlotCandidate } from './days-api'
import { coverageLabel, plannedPackLines } from './freezer-packs'
import { SlotPickerDrawer } from './SlotPickerDrawer'
import { candidateRuleLabel, noSuitableOptionLines } from './slot-rules'

/** What the backend answers for the day's candidates. */
const CANDIDATES: SlotCandidate[] = [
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

let backend: MockBackend
let candidates = CANDIDATES
const onOpenChange = vi.fn()

beforeEach(async () => {
  // The candidates as above, no ready-made boxes (SlotPickerDrawer.freezer
  // has those), and a pick answers with the plan. The rest is the mock's.
  backend = await serveMockBackend({
    intercept: (request) => {
      const { pathname } = new URL(request.url)
      if (pathname === '/api/v1/freezer-meals') return Response.json([])
      if (pathname === '/api/v1/plans/plan-1/days/2026-12-15/candidates') {
        return Response.json(candidates)
      }
      if (pathname === '/api/v1/plans/plan-1/days/2026-12-15/dinner') {
        return Response.json({
          ...plan,
          unusedBought: null
        })
      }
      return undefined
    }
  })
})

afterEach(() => {
  cleanup()
  onOpenChange.mockReset()
  candidates = CANDIDATES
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
      swapDates: [],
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

function renderDrawer(drawerPlan: Plan = plan, recipes = seedRecipes()) {
  const { ingredients, proteinFamilies } = seedData()
  render(
    <QueryClientProvider client={createQueryClient()}>
      <SlotPickerDrawer
        open
        onOpenChange={onOpenChange}
        plan={drawerPlan}
        date="2026-12-15"
        recipes={recipes}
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

  it('shows the side’s time when it is the longest, and names it in the warning (#362)', async () => {
    const slow = {
      recipeId: REC_ROSTAD_BROCCOLI,
      cookingMinutes: 45
    }
    candidates = [
      {
        recipeId: REC_FLASKFILE,
        coverage: 'none',
        packs: [],
        brokenRules: [
          {
            rule: 'weekdayTime',
            maxMinutes: 40,
            side: slow
          }
        ]
      }
    ]
    renderDrawer(
      plan,
      seedRecipes().map((recipe) => ({
        ...recipe,
        cookingMinutes: recipe.id === REC_ROSTAD_BROCCOLI ? 45 : 30
      }))
    )
    await screen.findByRole('list', {
      name: tk('planForms.slotPicker.listLabel')
    })
    const [flaskfile] = recipeNames()
    expect(flaskfile).toContain(cookingTime(45))
    expect(flaskfile).not.toContain(cookingTime(30))
    expect(flaskfile).toContain(
      tk('plan.slotRules.sideTime', {
        side: 'Ugnsrostad broccoli',
        minutes: 45,
        max: 40
      })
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
    // On the plan's day, and the drawer closes once it's saved.
    await waitFor(() => expect(onOpenChange).toHaveBeenCalledWith(false))
    expect(backend.requests).toContain(
      'PUT /api/v1/plans/plan-1/days/2026-12-15/dinner'
    )
  })

  it('shows the heart on favourites and filters to them with the search (#330)', async () => {
    renderDrawer(
      plan,
      seedRecipes().map((recipe) => ({
        ...recipe,
        favourite: recipe.id !== REC_WRAPS
      }))
    )
    await screen.findByRole('list', {
      name: tk('planForms.slotPicker.listLabel')
    })
    expect(
      screen.getAllByText(tk('planForms.slotPicker.favourite'))
    ).toHaveLength(2)
    const filter = screen.getByRole('button', {
      name: tk('planForms.slotPicker.favouritesFilter', {
        recipes: 2
      })
    })
    fireEvent.click(filter)
    expect(filter.getAttribute('aria-pressed')).toBe('true')
    expect(recipeNames()).toHaveLength(2)
    expect(screen.queryByText(/Baconwraps/)).toBeNull()
    fireEvent.change(screen.getByRole('searchbox'), {
      target: {
        value: 'köttfärs'
      }
    })
    expect(recipeNames()).toHaveLength(1)
  })
})
