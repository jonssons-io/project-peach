// @vitest-environment jsdom

import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  ING_BROCCOLI,
  REC_FLASKFILE,
  REC_KOTTFARSSAS,
  REC_ROSTAD_BROCCOLI,
  REC_WRAPS
} from '@/api/mock-ids'
import { seedData } from '@/features/ingredients/mock-api'
import type { PreferredSide } from '@/features/recipes/api'
import { seedRecipes } from '@/features/recipes/mock-api'
import type { Plan, PlanDay } from './api'
import { PlanWeeks } from './PlanWeeks'

vi.mock('@tanstack/react-router', () => ({
  Link: ({
    children,
    params
  }: {
    children: ReactNode
    params: {
      recipeId: string
    }
  }) => <a href={`/recipes/${params.recipeId}`}>{children}</a>
}))

afterEach(cleanup)

const broccoli: PreferredSide = {
  kind: 'ingredient',
  ingredientId: ING_BROCCOLI
}
const rostad: PreferredSide = {
  kind: 'recipe',
  recipeId: REC_ROSTAD_BROCCOLI
}

const day = (
  date: string,
  recipeId: string,
  side: PreferredSide | null,
  extra: Partial<NonNullable<PlanDay['dinner']>> = {}
): PlanDay => ({
  date,
  dinner: {
    recipeId,
    servings: 4,
    leftoversOf: null,
    fromFreezer: [],
    packs: [],
    side,
    extra: null,
    ...extra
  },
  noSuitableOption: null,
  brokenRules: []
})

// Fläskfilé has Ugnsrostad broccoli (a side recipe), Köttfärssås has broccoli
// (an ingredient), and Baconwraps has no sides.
const plan: Plan = {
  id: 'plan-1',
  firstDay: '2026-12-21',
  lastDay: '2026-12-25',
  status: 'draft',
  days: [
    day('2026-12-21', REC_FLASKFILE, rostad),
    day('2026-12-22', REC_KOTTFARSSAS, broccoli),
    day('2026-12-23', REC_KOTTFARSSAS, broccoli, {
      leftoversOf: '2026-12-22'
    }),
    day('2026-12-24', REC_WRAPS, null),
    day('2026-12-25', REC_FLASKFILE, null, {
      fromFreezer: [
        {
          mealId: 'm1',
          recipeId: REC_FLASKFILE,
          servings: 4
        }
      ]
    })
  ]
}

function renderPlan(props: Partial<Parameters<typeof PlanWeeks>[0]> = {}) {
  render(
    <PlanWeeks
      plan={plan}
      recipes={seedRecipes()}
      ingredients={seedData().ingredients}
      today="2026-12-21"
      events={[
        {
          id: 'e1',
          date: '2026-12-23',
          kind: 'needLeftovers',
          source: {
            from: 'day',
            date: '2026-12-22'
          },
          note: null
        }
      ]}
      {...props}
    />
  )
}

const cell = (date: RegExp) =>
  screen
    .getAllByRole('listitem')
    .find((item) => date.test(item.textContent ?? '')) as HTMLElement

const openMenu = (name: RegExp) =>
  fireEvent.keyDown(
    screen.getByRole('button', {
      name
    }),
    {
      key: 'Enter'
    }
  )

describe('PlanWeeks sides (#73)', () => {
  it('shows each dinner’s side, a leftovers day’s too, but no freezer day’s', () => {
    renderPlan()
    expect(cell(/^Mån 21/).textContent).toContain(
      'Tillbehör: Ugnsrostad broccoli'
    )
    expect(cell(/^Tis 22/).textContent).toContain('Tillbehör: Broccoli')
    expect(cell(/^Ons 23/).textContent).toContain('Tillbehör: Broccoli')
    expect(cell(/^Tor 24/).textContent).not.toContain('Tillbehör')
    expect(cell(/^Fre 25/).textContent).not.toContain('Tillbehör')
  })

  it('opens a side recipe like the dinner, and links to it without a drawer', () => {
    const onOpenRecipe = vi.fn()
    renderPlan({
      onOpenRecipe
    })
    fireEvent.click(
      screen.getByRole('button', {
        name: /^Tillbehör: ?Ugnsrostad broccoli$/
      })
    )
    expect(onOpenRecipe).toHaveBeenCalledWith(
      REC_ROSTAD_BROCCOLI,
      '2026-12-21',
      4
    )
    // An ingredient side is plain text.
    expect(
      screen.queryByRole('button', {
        name: /^Tillbehör: ?Broccoli$/
      })
    ).toBeNull()

    cleanup()
    renderPlan()
    expect(
      screen
        .getByRole('link', {
          name: /^Tillbehör: ?Ugnsrostad broccoli$/
        })
        .getAttribute('href')
    ).toBe(`/recipes/${REC_ROSTAD_BROCCOLI}`)
  })

  it('changes or removes a side from the day’s menu', () => {
    const onSetSide = vi.fn()
    renderPlan({
      onSetSide
    })
    openMenu(/^Fler val tis 22 dec/)
    fireEvent.keyDown(
      screen.getByRole('menuitem', {
        name: 'Byt tillbehör'
      }),
      {
        key: 'ArrowRight'
      }
    )
    const options = screen.getAllByRole('menuitemradio')
    expect(options.map((o) => o.textContent)).toEqual([
      'Broccoli',
      'Inget tillbehör'
    ])
    expect(options[0].getAttribute('aria-checked')).toBe('true')
    fireEvent.click(options[1])
    expect(onSetSide).toHaveBeenCalledWith('2026-12-22', null)
  })

  it('offers no side change on a leftovers day or a recipe without sides', () => {
    renderPlan({
      onSetSide: vi.fn(),
      onReroll: vi.fn()
    })
    for (const name of [
      /^Fler val ons 23 dec/,
      /^Fler val tor 24 dec/
    ]) {
      const button = screen.queryByRole('button', {
        name
      })
      if (!button) continue
      openMenu(name)
      expect(
        screen.queryByRole('menuitem', {
          name: 'Byt tillbehör'
        })
      ).toBeNull()
      fireEvent.keyDown(document.activeElement ?? document.body, {
        key: 'Escape'
      })
    }
  })
})
