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
import { tk } from '@/test/tk'
import type { Plan, PlanDay } from './api'
import { formatWeekdayAndDay } from './dates'
import { candidatesQueryOptions, type SlotCandidate } from './days-api'
import { eventKindLabel, eventSummary } from './events'
import type { PlanEvent } from './events-api'
import { PlanWeeks } from './PlanWeeks'
import { candidateRuleLabel } from './slot-rules'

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

/** "tis 22 dec", as the plan names a day in the middle of a text. */
const dayText = formatWeekdayAndDay
/** The name of a day's menu button. */
const menuLabel = (date: string) =>
  tk('planWeeks.menu.label', {
    day: dayText(date)
  })
/** Matches a text that starts with the key, whatever its values. */
const startsWithKey = (key: string) =>
  new RegExp(`^${key.replaceAll('.', '\\.')}`)

const brokenRules: PlanDay['brokenRules'] = [
  {
    rule: 'limitedTime',
    maxMinutes: 20
  },
  {
    rule: 'missingTag',
    tag: 'Kräftor'
  }
]

const day = (
  date: string,
  recipeId: string | null,
  extra: Partial<PlanDay> = {}
): PlanDay => ({
  date,
  dinner: recipeId
    ? {
        recipeId,
        recipeName: 'Recept',
        servings: 4,
        leftoversOf: null,
        fromFreezer: [],
        packs: [],
        sides: [],
        extra: null
      }
    : null,
  noSuitableOption: null,
  brokenRules: [],
  swapDates: [],
  ...extra
})

const plan: Plan = {
  id: 'plan-1',
  firstDay: '2026-12-19',
  lastDay: '2026-12-23',
  status: 'active',
  keepLaterDinners: null,
  keepHandAddedDinners: null,
  days: [
    // What the backend answers (#415), not what the app would work out: 22 Dec
    // can't move to 21 Dec, which nothing else here explains.
    day('2026-12-19', REC_FLASKFILE, {
      swapDates: []
    }),
    day('2026-12-20', null, {
      swapDates: []
    }),
    day('2026-12-21', REC_FLASKFILE, {
      brokenRules,
      swapDates: [
        '2026-12-20'
      ]
    }),
    day('2026-12-22', REC_KOTTFARSSAS, {
      swapDates: [
        '2026-12-20',
        '2026-12-23'
      ]
    }),
    {
      ...day('2026-12-23', REC_KOTTFARSSAS),
      dinner: {
        recipeId: REC_KOTTFARSSAS,
        recipeName: 'Recept',
        servings: 4,
        leftoversOf: '2026-12-22',
        fromFreezer: [],
        packs: [],
        sides: [],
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

const openMenu = (date: string) =>
  fireEvent.keyDown(
    screen.getByRole('button', {
      name: menuLabel(date)
    }),
    {
      key: 'Enter'
    }
  )

describe('PlanWeeks editing (#67)', () => {
  it('lets only days with somewhere to go be moved', () => {
    renderPlan()
    // Not those with an empty list, or an answer without one.
    expect(
      screen
        .getAllByRole('button', {
          name: startsWithKey('planWeeks.drag.gripLabel')
        })
        .map((button) => button.getAttribute('aria-label'))
    ).toEqual([
      tk('planWeeks.drag.gripLabel', {
        day: dayText('2026-12-21')
      }),
      tk('planWeeks.drag.gripLabel', {
        day: dayText('2026-12-22')
      })
    ])
  })

  it('re-rolls a dinner from its menu', () => {
    const { onReroll } = renderPlan()
    openMenu('2026-12-22')
    fireEvent.click(
      screen.getByRole('menuitem', {
        name: tk('planWeeks.menu.reroll')
      })
    )
    expect(onReroll).toHaveBeenCalledWith('2026-12-22')
  })

  it('takes a dinner away from its menu', () => {
    const { onClear } = renderPlan()
    openMenu('2026-12-22')
    fireEvent.click(
      screen.getByRole('menuitem', {
        name: tk('planWeeks.menu.removeDinner')
      })
    )
    expect(onClear).toHaveBeenCalledWith('2026-12-22')
  })

  it('reads the candidates again on every open, as any edit can change them', () => {
    expect(candidatesQueryOptions(plan.id, '2026-12-22').staleTime).toBe(0)
  })

  it('disables Nytt förslag when no other recipe passes the rules', async () => {
    // Only the day's own recipe, and one that breaks a rule.
    const { onReroll } = renderPlan([
      candidate(REC_KOTTFARSSAS),
      candidate(REC_WRAPS, true)
    ])
    openMenu('2026-12-22')
    await waitFor(() =>
      expect(
        screen
          .getByRole('menuitem', {
            name: startsWithKey('planWeeks.menu.reroll')
          })
          .getAttribute('aria-disabled')
      ).toBe('true')
    )
    expect(
      screen.getByRole('menuitem', {
        name: startsWithKey('planWeeks.menu.reroll')
      }).textContent
    ).toContain(tk('planWeeks.menu.noOtherRecipe'))
    fireEvent.click(
      screen.getByRole('menuitem', {
        name: startsWithKey('planWeeks.menu.reroll')
      })
    )
    expect(onReroll).not.toHaveBeenCalled()
  })

  it('shows a confirmed plan’s conditions in the footer, edited from the menu', () => {
    const onEditEvent = vi.fn()
    const onAddEvent = vi.fn()
    const moreServings: PlanEvent = {
      id: 'e1',
      date: '2026-12-22',
      kind: 'moreServings',
      servings: 8,
      note: null
    }
    render(
      <PlanWeeks
        plan={plan}
        recipes={seedRecipes()}
        today="2026-12-20"
        events={[
          moreServings,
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
    expect(screen.getByText(eventKindLabel('moreServings'))).toBeTruthy()
    expect(
      screen.getByText(
        tk('planWeeks.condition.maxMinutes', {
          minutes: 65
        })
      )
    ).toBeTruthy()
    expect(screen.getByText('Fest')).toBeTruthy()
    // A special day's comment replaces its tag, and isn't shown twice.
    expect(screen.getAllByText('Mormor fyller 80')).toHaveLength(1)
    expect(
      screen.queryByRole('button', {
        name: startsWithKey('planWeeks.condition.change')
      })
    ).toBeNull()

    openMenu('2026-12-22')
    fireEvent.keyDown(
      screen.getByRole('menuitem', {
        name: tk('planWeeks.menu.editConditions')
      }),
      {
        key: 'ArrowRight'
      }
    )
    fireEvent.click(
      screen.getByRole('menuitem', {
        name: tk('planWeeks.condition.kindWithSummary', {
          kind: eventKindLabel('moreServings'),
          summary: eventSummary(moreServings)
        })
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
    openMenu('2026-12-22')
    expect(
      screen.queryByRole('menuitem', {
        name: tk('planWeeks.menu.editConditions')
      })
    ).toBeNull()
    fireEvent.click(
      screen.getByRole('menuitem', {
        name: tk('planWeeks.menu.addCondition')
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
    openMenu('2026-12-22')
    fireEvent.click(
      screen.getByRole('menuitem', {
        name: tk('planWeeks.pickRecipe')
      })
    )
    expect(onPickRecipe).toHaveBeenCalledWith('2026-12-22')
    // Only an empty day has the button in the day itself.
    expect(
      screen.getAllByRole('button', {
        name: startsWithKey('planWeeks.pickRecipe')
      })
    ).toHaveLength(1)
  })

  it('moves a dinner from its menu to the days the backend lists (#415)', () => {
    const { onSwap } = renderPlan()
    openMenu('2026-12-22')
    fireEvent.keyDown(
      screen.getByRole('menuitem', {
        name: tk('planWeeks.menu.moveTo')
      }),
      {
        key: 'ArrowRight'
      }
    )
    // The targets start with their day.
    const targets = screen
      .getAllByRole('menuitem')
      .filter((item) =>
        plan.days.some((d) => item.textContent?.startsWith(dayText(d.date)))
      )
    expect(targets.map((item) => item.textContent)).toEqual([
      dayText('2026-12-20') + tk('planWeeks.menu.emptyDay'),
      `${dayText('2026-12-23')}Köttfärssås`
    ])
    fireEvent.click(targets[0])
    expect(onSwap).toHaveBeenCalledWith('2026-12-22', '2026-12-20')
  })

  it('shows the rules a day breaks', () => {
    renderPlan()
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('planWeeks.day.brokenRules', {
          count: 2
        })
      })
    )
    const popover = screen.getByRole('dialog')
    expect(
      within(popover)
        .getAllByRole('listitem')
        .map((item) => item.textContent)
    ).toEqual(brokenRules.map((rule) => candidateRuleLabel(rule, '2026-12-21')))
  })
})
