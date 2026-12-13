import { describe, expect, it } from 'vitest'
import { unitShort } from '@/features/ingredients/labels'
import {
  amountText,
  formatAmount,
  parseAmount,
  roundAmount,
  scaleAmount
} from './scale'

describe('scaleAmount', () => {
  it('scales by the ratio of servings', () => {
    expect(scaleAmount(600, 4, 2)).toBe(300)
    expect(scaleAmount(600, 4, 6)).toBe(900)
    expect(scaleAmount(1, 3, 2)).toBeCloseTo(0.667)
  })
})

describe('roundAmount', () => {
  it('rounds grams and millilitres to whole numbers from 10', () => {
    expect(roundAmount(333.33, 'g')).toBe(333)
    expect(roundAmount(12.6, 'ml')).toBe(13)
  })

  it('keeps one decimal under 10', () => {
    expect(roundAmount(2.66, 'g')).toBe(2.7)
    expect(roundAmount(0.01, 'g')).toBe(0.1)
  })

  it('rounds pieces to the nearest half, never below a half', () => {
    expect(roundAmount(2.3, 'pieces')).toBe(2.5)
    expect(roundAmount(2.2, 'pieces')).toBe(2)
    expect(roundAmount(0.1, 'pieces')).toBe(0.5)
  })
})

describe('formatAmount', () => {
  it('uses a decimal comma and the short unit', () => {
    expect(formatAmount(2.66, 'g')).toBe(`2,7 ${unitShort('g')}`)
    expect(formatAmount(1500, 'ml')).toBe(`1 500 ${unitShort('ml')}`)
  })

  it('shows halves of pieces as ½', () => {
    expect(formatAmount(1.5, 'pieces')).toBe(`1½ ${unitShort('pieces')}`)
    expect(formatAmount(0.4, 'pieces')).toBe(`½ ${unitShort('pieces')}`)
    expect(formatAmount(3, 'pieces')).toBe(`3 ${unitShort('pieces')}`)
  })
})

describe('parseAmount', () => {
  it('reads a decimal comma or point', () => {
    expect(parseAmount('1,5')).toBe(1.5)
    expect(parseAmount(' 250 ')).toBe(250)
    expect(parseAmount('0.5')).toBe(0.5)
  })

  it('rejects anything that is not a number', () => {
    expect(parseAmount('')).toBeUndefined()
    expect(parseAmount('abc')).toBeUndefined()
    expect(parseAmount('-2')).toBeUndefined()
    expect(parseAmount('1,2,3')).toBeUndefined()
  })

  it('round-trips through amountText', () => {
    expect(parseAmount(amountText(0.75))).toBe(0.75)
  })
})
