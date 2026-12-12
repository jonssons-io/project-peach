// @vitest-environment jsdom
import { act, renderHook } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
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

afterEach(() => dismissUnusedBought())

describe('unused bought texts', () => {
  it('names the dropped dinner with its day', () => {
    expect(unusedBoughtLead(warning, (id) => names[id])).toBe(
      'Kycklinggryta (tis 15 dec) är inte längre planerad, men det som köptes till den behövs inte nu:'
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
      'Kycklinggryta (tis 15 dec) och Tacos (ons 16 dec) är inte längre planerade, men det som köptes till dem behövs inte nu:'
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
    ).toBe('Efter ändringen behövs inte allt som redan är köpt:')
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
      'Kycklinggryta flyttades från tor 17 dec till tor 24 dec. Färskvarorna till den är redan köpta och kan hinna bli dåliga:'
    )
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

  it('shows a warning, and a later change without one hides it', () => {
    const { result } = renderHook(() => useUnusedBought())
    act(() =>
      reportUnusedBought({
        unusedBought: warning
      })
    )
    expect(result.current).toEqual(warning)
    act(() => reportUnusedBought({}))
    expect(result.current).toEqual(warning)
    act(() =>
      reportUnusedBought({
        unusedBought: null
      })
    )
    expect(result.current).toBeNull()
  })
})
