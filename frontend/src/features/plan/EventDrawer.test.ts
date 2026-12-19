import { describe, expect, it } from 'vitest'
import { t } from '@/lib/i18n'
import { tk } from '@/test/tk'
import { conflictMessage } from './EventDrawer'

describe('conflictMessage (#207)', () => {
  it('gives each 409 code its own message', () => {
    expect(conflictMessage('eventKindTaken', t)).toBe(
      tk('planForms.eventDrawer.conflict.eventKindTaken')
    )
    expect(conflictMessage('eventKindsClash', t)).toBe(
      tk('planForms.eventDrawer.conflict.eventKindsClash')
    )
    expect(conflictMessage('leftoversSourceInUse', t)).toBe(
      tk('planForms.eventDrawer.conflict.leftoversSourceInUse')
    )
    expect(conflictMessage('leftoversSourceNotCooking', t)).toBe(
      tk('planForms.eventDrawer.conflict.leftoversSourceNotCooking')
    )
    expect(conflictMessage('mealReserved', t)).toBe(
      tk('planForms.eventDrawer.conflict.mealReserved')
    )
  })

  it('falls back to the plain message without an event code', () => {
    const plain = tk('planForms.eventDrawer.saveFailed')
    expect(conflictMessage(undefined, t)).toBe(plain)
    expect(conflictMessage('duplicateName', t)).toBe(plain)
  })
})
