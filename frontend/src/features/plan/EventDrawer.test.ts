import { describe, expect, it } from 'vitest'
import { t } from '@/lib/i18n'
import { tk } from '@/test/tk'
import { conflictMessage } from './EventDrawer'

describe('conflictMessage (#207)', () => {
  it('gives each 409 code its own message', () => {
    expect(
      conflictMessage(
        {
          code: 'eventKindTaken'
        },
        t
      )
    ).toBe(tk('planForms.eventDrawer.conflict.eventKindTaken'))
    expect(
      conflictMessage(
        {
          code: 'eventKindsClash'
        },
        t
      )
    ).toBe(tk('planForms.eventDrawer.conflict.eventKindsClash'))
    expect(
      conflictMessage(
        {
          code: 'leftoversSourceInUse'
        },
        t
      )
    ).toBe(tk('planForms.eventDrawer.conflict.leftoversSourceInUse'))
    expect(
      conflictMessage(
        {
          code: 'leftoversSourceNotCooking'
        },
        t
      )
    ).toBe(tk('planForms.eventDrawer.conflict.leftoversSourceNotCooking'))
    expect(
      conflictMessage(
        {
          code: 'mealReserved'
        },
        t
      )
    ).toBe(tk('planForms.eventDrawer.conflict.mealReserved'))
  })

  it('falls back to the plain message without a known code', () => {
    const plain = tk('planForms.eventDrawer.saveFailed')
    expect(
      conflictMessage(
        {
          status: 422
        },
        t
      )
    ).toBe(plain)
    expect(
      conflictMessage(
        {
          code: 'somethingNew'
        },
        t
      )
    ).toBe(plain)
    expect(conflictMessage(new Error('offline'), t)).toBe(plain)
  })
})
