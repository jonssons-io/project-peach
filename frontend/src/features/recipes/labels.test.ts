import { describe, expect, it } from 'vitest'
import { tk } from '@/test/tk'
import { recipeDeleteErrorMessage, recipeSaveErrorMessage } from './labels'

const conflict = (code?: string) => ({
  status: 409,
  title: 'Conflict',
  code
})

describe('recipe error messages', () => {
  it('names a duplicate for a save 409, with or without its code', () => {
    const duplicate = tk('recipes.errors.duplicateName', {
      name: 'Tacos'
    })
    expect(recipeSaveErrorMessage(conflict('duplicateName'), ' Tacos ')).toBe(
      duplicate
    )
    expect(recipeSaveErrorMessage(conflict(), 'Tacos')).toBe(duplicate)
    expect(
      recipeSaveErrorMessage(
        {
          status: 500
        },
        'Tacos'
      )
    ).toBe(tk('recipes.errors.saveFailed'))
  })

  it('names the freezer for a delete 409 (#173)', () => {
    const inUse = tk('recipes.errors.deleteInUse', {
      name: 'Tacos'
    })
    expect(recipeDeleteErrorMessage(conflict('inUse'), 'Tacos')).toBe(inUse)
    expect(recipeDeleteErrorMessage(conflict(), 'Tacos')).toBe(inUse)
    expect(recipeDeleteErrorMessage(new TypeError('offline'), 'Tacos')).toBe(
      tk('recipes.errors.deleteFailed')
    )
  })
})
