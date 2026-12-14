import { describe, expect, it } from 'vitest'
import {
  amountFromMeasured,
  emptyDraft,
  importErrorKind,
  measuredFromTyped,
  mergeLines,
  scaleFactor,
  servingsNumber
} from './import'
import { parseAmount } from './scale'

const problem = (status: number, code?: string) => ({
  status,
  code
})

describe('amountFromMeasured', () => {
  it('gives the measured amount when the ingredient has the same kind of unit', () => {
    expect(
      amountFromMeasured(
        {
          amount: 500,
          unit: 'g'
        },
        {
          baseUnit: 'g'
        },
        1
      )
    ).toBe('500')
  })

  it('leaves the amount empty for another kind of unit, or no ingredient', () => {
    const measured = {
      amount: 200,
      unit: 'g'
    } as const
    expect(
      amountFromMeasured(
        measured,
        {
          baseUnit: 'ml'
        },
        1
      )
    ).toBe('')
    expect(amountFromMeasured(measured, undefined, 1)).toBe('')
    expect(
      amountFromMeasured(
        null,
        {
          baseUnit: 'g'
        },
        1
      )
    ).toBe('')
  })

  it('scales with the servings and rounds like the recipe view', () => {
    const measured = {
      amount: 250,
      unit: 'g'
    } as const
    expect(
      amountFromMeasured(
        measured,
        {
          baseUnit: 'g'
        },
        6 / 4
      )
    ).toBe('375')
    expect(
      amountFromMeasured(
        {
          amount: 1,
          unit: 'ml'
        },
        {
          baseUnit: 'ml'
        },
        1.5
      )
    ).toBe('1,5')
  })
})

describe('amountFromMeasured with fractional pieces', () => {
  it('keeps half a piece (½ gul lök) as 0,5 and parses back', () => {
    const text = amountFromMeasured(
      {
        amount: 0.5,
        unit: 'pieces'
      },
      {
        baseUnit: 'pieces'
      },
      1
    )
    expect(text).toBe('0,5')
    expect(parseAmount(text)).toBe(0.5)
  })
})

describe('scaleFactor', () => {
  it('scales from the page servings to the typed ones', () => {
    expect(scaleFactor(24, 6)).toBe(0.25)
  })

  it('does not scale without a basis or typed servings', () => {
    expect(scaleFactor(null, 6)).toBe(1)
    expect(scaleFactor(24, undefined)).toBe(1)
  })
})

describe('measuredFromTyped', () => {
  it('keeps a typed amount for the servings it was typed at', () => {
    // 3 dl typed at double the page's servings is 1.5 dl at the page's.
    expect(measuredFromTyped(300, 'ml', 2)).toEqual({
      amount: 150,
      unit: 'ml'
    })
  })
})

describe('servingsNumber', () => {
  const limits = {
    min: 1,
    max: 20
  }
  it('takes whole numbers in range only', () => {
    expect(servingsNumber(' 6 ', limits)).toBe(6)
    expect(servingsNumber('', limits)).toBeUndefined()
    expect(servingsNumber('0', limits)).toBeUndefined()
    expect(servingsNumber('2,5', limits)).toBeUndefined()
    expect(servingsNumber('21', limits)).toBeUndefined()
  })
})

describe('mergeLines', () => {
  it('sums lines of the same ingredient into the first, in order', () => {
    expect(
      mergeLines([
        {
          ingredientId: 'a',
          amount: 0.1
        },
        {
          ingredientId: 'b',
          amount: 5
        },
        {
          ingredientId: 'a',
          amount: 0.2
        }
      ])
    ).toEqual([
      {
        ingredientId: 'a',
        amount: 0.3
      },
      {
        ingredientId: 'b',
        amount: 5
      }
    ])
  })

  it('does not merge lines with no ingredient, or change its input', () => {
    const lines = [
      {
        ingredientId: '',
        amount: 1
      },
      {
        ingredientId: '',
        amount: 2
      }
    ]
    expect(mergeLines(lines)).toHaveLength(2)
    expect(lines[0].amount).toBe(1)
  })
})

describe('importErrorKind', () => {
  it('tells the contract codes apart', () => {
    expect(importErrorKind(problem(422, 'linkNotAllowed'))).toBe(
      'linkNotAllowed'
    )
    expect(importErrorKind(problem(422, 'pageNotReadable'))).toBe('unreadable')
    expect(importErrorKind(problem(422, 'noRecipeOnPage'))).toBe('unreadable')
  })

  it('treats a 422 with no code, other statuses and a network error as other', () => {
    expect(importErrorKind(problem(422))).toBe('other')
    expect(importErrorKind(problem(405))).toBe('other')
    expect(importErrorKind(new TypeError('Failed to fetch'))).toBe('other')
  })

  it('knows when the client gave up', () => {
    expect(importErrorKind(new DOMException('aborted', 'AbortError'))).toBe(
      'timeout'
    )
  })
})

describe('emptyDraft', () => {
  it('keeps only the link', () => {
    expect(emptyDraft('https://x.se/r')).toMatchObject({
      name: null,
      lines: [],
      sourceUrl: 'https://x.se/r'
    })
  })
})
