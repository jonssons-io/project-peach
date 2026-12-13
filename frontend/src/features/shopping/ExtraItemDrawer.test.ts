import { describe, expect, it } from 'vitest'
import { CAT_1 } from '@/api/mock-ids'
import { amountError, toExtraItem } from './ExtraItemDrawer'

describe('toExtraItem', () => {
  it('trims the name and leaves out the unit without an amount', () => {
    expect(
      toExtraItem(
        {
          name: '  Tandkräm ',
          amount: ' ',
          unit: 'pieces',
          storeCategoryId: '',
          saveAsUsual: false
        },
        'x1'
      )
    ).toEqual({
      id: 'x1',
      name: 'Tandkräm',
      amount: null,
      unit: null,
      storeCategoryId: null
    })
  })

  it('reads a Swedish decimal amount with its unit', () => {
    expect(
      toExtraItem(
        {
          name: 'Kaffe',
          amount: '1,5',
          unit: 'g',
          storeCategoryId: CAT_1,
          saveAsUsual: false
        },
        'x2'
      )
    ).toMatchObject({
      amount: 1.5,
      unit: 'g',
      storeCategoryId: CAT_1
    })
  })
})

describe('amountError', () => {
  it('allows an empty amount or a positive number', () => {
    expect(amountError('')).toBeUndefined()
    expect(amountError('2')).toBeUndefined()
    expect(amountError('0,5')).toBeUndefined()
  })

  it('refuses zero, negatives and text', () => {
    expect(amountError('0')).toBeDefined()
    expect(amountError('-1')).toBeDefined()
    expect(amountError('två')).toBeDefined()
  })
})
