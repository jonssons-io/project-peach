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
import { tk } from '@/test/tk'
import type { Plan, PlanDay } from './api'
import { formatDay, formatWeekdayAndDay, weekdayShort } from './dates'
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

/** The name of a day's menu button. */
const menuLabel = (date: string) =>
  tk('planWeeks.menu.label', {
    day: formatWeekdayAndDay(date)
  })
/** "Tis 22 dec", a day's heading. */
const dayLabel = (date: string) =>
  tk('planWeeks.dayLabel', {
    weekday: weekdayShort(date),
    day: formatDay(date)
  })
/** A side under its dinner: the screen reader prefix, then the name. */
const sideText = (name: string) => `${tk('planWeeks.side.srPrefix')} ${name}`
/** The same as a link's or button's name, where the space may be trimmed. */
const sideName = (name: string) =>
  new RegExp(
    `^${tk('planWeeks.side.srPrefix').replaceAll('.', '\\.')} ?${name}$`
  )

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
    recipeName: 'Recept',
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
  keepLaterDinners: true,
  keepHandAddedDinners: true,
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
          recipeName: 'Fläskfilé',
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

const cell = (date: string) =>
  screen
    .getAllByRole('listitem')
    .find((item) => item.textContent?.startsWith(dayLabel(date))) as HTMLElement

const openMenu = (date: string) =>
  fireEvent.keyDown(
    screen.getByRole('button', {
      name: menuLabel(date)
    }),
    {
      key: 'Enter'
    }
  )

describe('PlanWeeks sides (#73)', () => {
  it('shows each dinner’s side, a leftovers day’s too, but no freezer day’s', () => {
    renderPlan()
    expect(cell('2026-12-21').textContent).toContain(
      sideText('Ugnsrostad broccoli')
    )
    expect(cell('2026-12-22').textContent).toContain(sideText('Broccoli'))
    expect(cell('2026-12-23').textContent).toContain(sideText('Broccoli'))
    expect(cell('2026-12-24').textContent).not.toContain(
      tk('planWeeks.side.srPrefix')
    )
    expect(cell('2026-12-25').textContent).not.toContain(
      tk('planWeeks.side.srPrefix')
    )
  })

  it('opens a side recipe like the dinner, and links to it without a drawer', () => {
    const onOpenRecipe = vi.fn()
    renderPlan({
      onOpenRecipe
    })
    fireEvent.click(
      screen.getByRole('button', {
        name: sideName('Ugnsrostad broccoli')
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
        name: sideName('Broccoli')
      })
    ).toBeNull()

    cleanup()
    renderPlan()
    expect(
      screen
        .getByRole('link', {
          name: sideName('Ugnsrostad broccoli')
        })
        .getAttribute('href')
    ).toBe(`/recipes/${REC_ROSTAD_BROCCOLI}`)
  })

  it('changes or removes a side from the day’s menu', () => {
    const onSetSide = vi.fn()
    renderPlan({
      onSetSide
    })
    openMenu('2026-12-22')
    fireEvent.keyDown(
      screen.getByRole('menuitem', {
        name: tk('planWeeks.menu.changeSide')
      }),
      {
        key: 'ArrowRight'
      }
    )
    const options = screen.getAllByRole('menuitemradio')
    expect(options.map((o) => o.textContent)).toEqual([
      'Broccoli',
      tk('planWeeks.menu.noSide')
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
    for (const date of [
      '2026-12-23',
      '2026-12-24'
    ]) {
      const button = screen.queryByRole('button', {
        name: menuLabel(date)
      })
      if (!button) continue
      openMenu(date)
      expect(
        screen.queryByRole('menuitem', {
          name: tk('planWeeks.menu.changeSide')
        })
      ).toBeNull()
      fireEvent.keyDown(document.activeElement ?? document.body, {
        key: 'Escape'
      })
    }
  })
})
