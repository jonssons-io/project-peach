// @vitest-environment jsdom

import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within
} from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { REC_FLASKFILE, REC_KOTTFARSSAS, REC_WRAPS } from '@/api/mock-ids'
import { seedRecipes } from '@/features/recipes/mock-api'
import type { Plan, PlanDay } from './api'
import { PlanWeeks } from './PlanWeeks'
import {
  type SlotCandidate,
  slotCandidatesQueryOptions
} from './slot-picker-api'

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

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

const day = (
  date: string,
  recipeId: string | null,
  extra: Partial<PlanDay> = {}
): PlanDay => ({
  date,
  dinner: recipeId
    ? {
        recipeId,
        servings: 4,
        leftoversOf: null,
        fromFreezer: [],
        packs: [],
        side: null,
        extra: null
      }
    : null,
  noSuitableOption: null,
  brokenRules: [],
  ...extra
})

const plan: Plan = {
  id: 'plan-1',
  firstDay: '2026-12-19',
  lastDay: '2026-12-23',
  status: 'active',
  days: [
    day('2026-12-19', REC_FLASKFILE),
    day('2026-12-20', null),
    day('2026-12-21', REC_FLASKFILE, {
      brokenRules: [
        {
          rule: 'limitedTime',
          maxMinutes: 20
        },
        {
          rule: 'missingTag',
          tag: 'Kräftor'
        }
      ]
    }),
    day('2026-12-22', REC_KOTTFARSSAS),
    {
      ...day('2026-12-23', REC_KOTTFARSSAS),
      dinner: {
        recipeId: REC_KOTTFARSSAS,
        servings: 4,
        leftoversOf: '2026-12-22',
        fromFreezer: [],
        packs: [],
        side: null,
        extra: null
      }
    }
  ]
}

/** The candidates for 22 Dec, as the picker's endpoint (#65) gives them. */
const candidate = (recipeId: string, broken = false): SlotCandidate => ({
  recipeId,
  coverage: 'none',
  packs: [],
  brokenRules: broken
    ? [
        {
          rule: 'recipeGap'
        }
      ]
    : []
})

function renderPlan(
  candidates: SlotCandidate[] = [
    candidate(REC_KOTTFARSSAS),
    candidate(REC_WRAPS)
  ]
) {
  const onSwap = vi.fn()
  const onReroll = vi.fn()
  const onClear = vi.fn()
  vi.spyOn(globalThis, 'fetch').mockImplementation(async () =>
    Response.json(candidates)
  )
  const client = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false
      }
    }
  })
  render(
    <QueryClientProvider client={client}>
      <PlanWeeks
        plan={plan}
        recipes={seedRecipes()}
        today="2026-12-20"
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
        onSwap={onSwap}
        onReroll={onReroll}
        onClear={onClear}
      />
    </QueryClientProvider>
  )
  return {
    onSwap,
    onReroll,
    onClear
  }
}

const openMenu = (name: RegExp) =>
  fireEvent.keyDown(
    screen.getByRole('button', {
      name
    }),
    {
      key: 'Enter'
    }
  )

describe('PlanWeeks editing (#67)', () => {
  it('lets only cooking days from today be moved', () => {
    renderPlan()
    // Not the past day, the empty day or the leftovers day.
    expect(
      screen
        .getAllByRole('button', {
          name: /^Flytta middagen/
        })
        .map((button) => button.getAttribute('aria-label'))
    ).toEqual([
      'Flytta middagen mån 21 dec',
      'Flytta middagen tis 22 dec'
    ])
  })

  it('re-rolls a dinner from its menu', () => {
    const { onReroll } = renderPlan()
    openMenu(/^Fler val tis 22 dec/)
    fireEvent.click(
      screen.getByRole('menuitem', {
        name: 'Nytt förslag'
      })
    )
    expect(onReroll).toHaveBeenCalledWith('2026-12-22')
  })

  it('takes a dinner away from its menu', () => {
    const { onClear } = renderPlan()
    openMenu(/^Fler val tis 22 dec/)
    fireEvent.click(
      screen.getByRole('menuitem', {
        name: 'Ta bort middagen'
      })
    )
    expect(onClear).toHaveBeenCalledWith('2026-12-22')
  })

  it('reads the candidates again on every open, as any edit can change them', () => {
    expect(slotCandidatesQueryOptions(plan.id, '2026-12-22').staleTime).toBe(0)
  })

  it('disables Nytt förslag when no other recipe passes the rules', async () => {
    // Only the day's own recipe, and one that breaks a rule.
    const { onReroll } = renderPlan([
      candidate(REC_KOTTFARSSAS),
      candidate(REC_WRAPS, true)
    ])
    openMenu(/^Fler val tis 22 dec/)
    await waitFor(() =>
      expect(
        screen
          .getByRole('menuitem', {
            name: /^Nytt förslag/
          })
          .getAttribute('aria-disabled')
      ).toBe('true')
    )
    expect(
      screen.getByRole('menuitem', {
        name: /^Nytt förslag/
      }).textContent
    ).toContain('Inget annat recept passar dagens regler.')
    fireEvent.click(
      screen.getByRole('menuitem', {
        name: /^Nytt förslag/
      })
    )
    expect(onReroll).not.toHaveBeenCalled()
  })

  it('shows a confirmed plan’s conditions in the footer, edited from the menu', () => {
    const onEditEvent = vi.fn()
    const onAddEvent = vi.fn()
    render(
      <PlanWeeks
        plan={plan}
        recipes={seedRecipes()}
        today="2026-12-20"
        events={[
          {
            id: 'e1',
            date: '2026-12-22',
            kind: 'moreServings',
            servings: 8,
            note: null
          },
          {
            id: 'e2',
            date: '2026-12-22',
            kind: 'limitedTime',
            maxMinutes: 65,
            note: null
          },
          {
            id: 'e3',
            date: '2026-12-22',
            kind: 'special',
            tag: 'Fest',
            note: null
          },
          {
            id: 'e4',
            date: '2026-12-21',
            kind: 'special',
            tag: 'Fest',
            note: 'Mormor fyller 80'
          }
        ]}
        onEditEvent={onEditEvent}
        onAddEvent={onAddEvent}
      />
    )
    // Short lines of information, not chips to click. The servings are
    // already in the body.
    expect(screen.getByText('Fler portioner')).toBeTruthy()
    expect(screen.getByText('Max 65 min')).toBeTruthy()
    expect(screen.getByText('Fest')).toBeTruthy()
    // A special day's comment replaces its tag, and isn't shown twice.
    expect(screen.getAllByText('Mormor fyller 80')).toHaveLength(1)
    expect(
      screen.queryByRole('button', {
        name: /^Ändra villkor/
      })
    ).toBeNull()

    openMenu(/^Fler val tis 22 dec/)
    fireEvent.keyDown(
      screen.getByRole('menuitem', {
        name: 'Editera villkor'
      }),
      {
        key: 'ArrowRight'
      }
    )
    fireEvent.click(
      screen.getByRole('menuitem', {
        name: 'Fler portioner: 8 port.'
      })
    )
    expect(onEditEvent).toHaveBeenCalledWith(
      expect.objectContaining({
        id: 'e1'
      })
    )
    cleanup()

    // A day without conditions offers to add one.
    render(
      <PlanWeeks
        plan={plan}
        recipes={seedRecipes()}
        today="2026-12-20"
        events={[]}
        onEditEvent={onEditEvent}
        onAddEvent={onAddEvent}
      />
    )
    openMenu(/^Fler val tis 22 dec/)
    expect(
      screen.queryByRole('menuitem', {
        name: 'Editera villkor'
      })
    ).toBeNull()
    fireEvent.click(
      screen.getByRole('menuitem', {
        name: 'Lägg till villkor'
      })
    )
    expect(onAddEvent).toHaveBeenCalledWith('2026-12-22')
  })

  it('opens a recipe in a drawer with the day’s servings', () => {
    const onOpenRecipe = vi.fn()
    render(
      <PlanWeeks
        plan={plan}
        recipes={seedRecipes()}
        today="2026-12-20"
        onOpenRecipe={onOpenRecipe}
      />
    )
    // A button, not a link to the recipe page.
    expect(screen.queryAllByRole('link')).toHaveLength(0)
    fireEvent.click(
      screen.getAllByRole('button', {
        name: 'Köttfärssås'
      })[0]
    )
    expect(onOpenRecipe).toHaveBeenCalledWith(REC_KOTTFARSSAS, '2026-12-22', 4)
  })

  it('opens the picker for a day with a dinner, from its menu', () => {
    const onPickRecipe = vi.fn()
    render(
      <PlanWeeks
        plan={plan}
        recipes={seedRecipes()}
        today="2026-12-20"
        onPickRecipe={onPickRecipe}
      />
    )
    openMenu(/^Fler val tis 22 dec/)
    fireEvent.click(
      screen.getByRole('menuitem', {
        name: 'Välj maträtt'
      })
    )
    expect(onPickRecipe).toHaveBeenCalledWith('2026-12-22')
    // Only an empty day has the button in the day itself.
    expect(
      screen.getAllByRole('button', {
        name: /^Välj maträtt/
      })
    ).toHaveLength(1)
  })

  it('moves a dinner from its menu to a cooking or empty day', () => {
    const { onSwap } = renderPlan()
    openMenu(/^Fler val tis 22 dec/)
    fireEvent.keyDown(
      screen.getByRole('menuitem', {
        name: 'Flytta till'
      }),
      {
        key: 'ArrowRight'
      }
    )
    const targets = screen
      .getAllByRole('menuitem')
      .filter((item) => /dec/.test(item.textContent ?? ''))
    // Not the past day or the leftovers day.
    expect(targets.map((item) => item.textContent)).toEqual([
      'sön 20 dectom dag',
      'mån 21 decFläskfilé med gräddsås'
    ])
    fireEvent.click(targets[0])
    expect(onSwap).toHaveBeenCalledWith('2026-12-22', '2026-12-20')
  })

  it('shows the rules a day breaks', () => {
    renderPlan()
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Bryter mot 2 regler'
      })
    )
    const popover = screen.getByRole('dialog')
    expect(
      within(popover)
        .getAllByRole('listitem')
        .map((item) => item.textContent)
    ).toEqual([
      'Tidsgräns: max 20 min',
      'Saknar taggen Kräftor'
    ])
  })
})
