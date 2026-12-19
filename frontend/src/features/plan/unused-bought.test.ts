// @vitest-environment jsdom
import { act, renderHook } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { tk } from '@/test/tk'
import { formatWeekdayAndDay } from './dates'
import {
  dismissUnusedBought,
  mayGoStaleLead,
  reportUnusedBought,
  type UnusedBought,
  unusedBoughtItemText,
  unusedBoughtLead,
  useUnusedBought
} from './unused-bought'

const warning: UnusedBought = {
  droppedDinners: [
    {
      date: '2026-12-15',
      recipeId: 'r1'
    }
  ],
  items: [
    {
      ingredientId: 'chicken',
      name: 'Kycklingfilé',
      amount: 1234,
      unit: 'g'
    }
  ],
  movedDinners: [],
  mayGoStale: []
}
const names: Record<string, string> = {
  r1: 'Kycklinggryta',
  r2: 'Tacos'
}

const dinnerOnDay = (recipe: string, date: string) =>
  tk('plan.unusedBought.dinnerOnDay', {
    recipe,
    day: formatWeekdayAndDay(date)
  })

afterEach(() => dismissUnusedBought())

describe('unused bought texts', () => {
  it('counts the dinners instead of naming them when there are more than three', () => {
    const dates = [
      '2026-12-15',
      '2026-12-16',
      '2026-12-17',
      '2026-12-18'
    ]
    expect(
      unusedBoughtLead(
        {
          ...warning,
          droppedDinners: dates.map((date) => ({
            date,
            recipeId: 'r1'
          }))
        },
        (id) => names[id]
      )
    ).toBe(
      tk('plan.unusedBought.leadManyDinners', {
        number: 4
      })
    )
  })

  it('names the dropped dinner with its day', () => {
    expect(unusedBoughtLead(warning, (id) => names[id])).toBe(
      tk('plan.unusedBought.lead', {
        count: 1,
        dinners: dinnerOnDay('Kycklinggryta', '2026-12-15')
      })
    )
  })

  it('joins several dinners', () => {
    expect(
      unusedBoughtLead(
        {
          ...warning,
          droppedDinners: [
            ...warning.droppedDinners,
            {
              date: '2026-12-16',
              recipeId: 'r2'
            }
          ]
        },
        (id) => names[id]
      )
    ).toBe(
      tk('plan.unusedBought.lead', {
        count: 2,
        // Joined the Swedish way, like names in a list.
        dinners: `${dinnerOnDay('Kycklinggryta', '2026-12-15')} och ${dinnerOnDay('Tacos', '2026-12-16')}`
      })
    )
  })

  it('says it plainly when no dinner was dropped', () => {
    expect(
      unusedBoughtLead(
        {
          ...warning,
          droppedDinners: []
        },
        (id) => names[id]
      )
    ).toBe(tk('plan.unusedBought.leadNoDinner'))
  })

  it('rounds amounts up like the shopping list', () => {
    expect(unusedBoughtItemText(warning.items[0])).toBe('Kycklingfilé 1,24 kg')
  })
})

describe('may go stale texts', () => {
  it('names the moved dinner with both days', () => {
    expect(
      mayGoStaleLead(
        {
          ...warning,
          movedDinners: [
            {
              recipeId: 'r1',
              from: '2026-12-17',
              to: '2026-12-24'
            }
          ]
        },
        (id) => names[id]
      )
    ).toBe(
      tk('plan.unusedBought.staleLeadOneDinner', {
        recipe: 'Kycklinggryta',
        from: formatWeekdayAndDay('2026-12-17'),
        to: formatWeekdayAndDay('2026-12-24')
      })
    )
  })

  it('joins several moved dinners', () => {
    const dinnerMoved = (recipe: string, from: string, to: string) =>
      tk('plan.unusedBought.dinnerMoved', {
        recipe,
        from: formatWeekdayAndDay(from),
        to: formatWeekdayAndDay(to)
      })
    expect(
      mayGoStaleLead(
        {
          ...warning,
          movedDinners: [
            {
              recipeId: 'r1',
              from: '2026-12-17',
              to: '2026-12-24'
            },
            {
              recipeId: 'r2',
              from: '2026-12-18',
              to: '2026-12-25'
            }
          ]
        },
        (id) => names[id]
      )
    ).toBe(
      tk('plan.unusedBought.staleLeadManyDinners', {
        dinners: `${dinnerMoved('Kycklinggryta', '2026-12-17', '2026-12-24')} och ${dinnerMoved('Tacos', '2026-12-18', '2026-12-25')}`
      })
    )
    expect(
      mayGoStaleLead(
        {
          ...warning,
          movedDinners: []
        },
        (id) => names[id]
      )
    ).toBe(tk('plan.unusedBought.staleLeadNoDinner'))
  })
})

describe('reportUnusedBought', () => {
  it('shows a warning about fresh goods only', () => {
    const { result } = renderHook(() => useUnusedBought())
    const stale = {
      ...warning,
      items: [],
      mayGoStale: warning.items
    }
    act(() =>
      reportUnusedBought({
        unusedBought: stale
      })
    )
    expect(result.current).toEqual(stale)
  })

  it('shows a warning, and a later change with null hides it', () => {
    const { result } = renderHook(() => useUnusedBought())
    act(() =>
      reportUnusedBought({
        unusedBought: warning
      })
    )
    expect(result.current).toEqual(warning)
    act(() =>
      reportUnusedBought({
        unusedBought: null
      })
    )
    expect(result.current).toBeNull()
  })

  it('shows nothing for an answer without the field', () => {
    const { result } = renderHook(() => useUnusedBought())
    act(() =>
      reportUnusedBought({
        unusedBought: warning
      })
    )
    act(() => reportUnusedBought({}))
    expect(result.current).toBeNull()
  })

  it('shows nothing for a warning with no goods to list', () => {
    const { result } = renderHook(() => useUnusedBought())
    act(() =>
      reportUnusedBought({
        unusedBought: {
          ...warning,
          items: []
        }
      })
    )
    expect(result.current).toBeNull()
  })
})
