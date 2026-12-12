import { describe, expect, it } from 'vitest'
import { recipeDeleteErrorMessage, recipeSaveErrorMessage } from './labels'

const conflict = (code?: string) => ({
  status: 409,
  title: 'Conflict',
  code
})

describe('recipe error messages', () => {
  it('names a duplicate for a save 409, with or without its code', () => {
    const duplicate =
      'Det finns redan ett recept som heter Tacos. Välj ett annat namn.'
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
    ).toBe('Det gick inte att spara. Försök igen.')
  })

  it('names the freezer for a delete 409 (#173)', () => {
    const inUse =
      'Det går inte att ta bort Tacos eftersom det finns färdiga portioner av receptet i frysen. Ta ut dem ur frysen först.'
    expect(recipeDeleteErrorMessage(conflict('inUse'), 'Tacos')).toBe(inUse)
    expect(recipeDeleteErrorMessage(conflict(), 'Tacos')).toBe(inUse)
    expect(recipeDeleteErrorMessage(new TypeError('offline'), 'Tacos')).toBe(
      'Det gick inte att ta bort receptet. Försök igen.'
    )
  })
})
