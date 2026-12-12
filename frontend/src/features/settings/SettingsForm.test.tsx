// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { SettingsForm, wholeNumberError } from './SettingsDrawer'
import { DEFAULT_SETTINGS, type HouseholdSettings } from './settings'

function renderForm(
  onSubmit: (values: HouseholdSettings) => Promise<void> = vi.fn(
    async () => undefined
  )
) {
  render(
    <SettingsForm
      initial={DEFAULT_SETTINGS}
      onSubmit={onSubmit}
      onCancel={() => undefined}
    />
  )
  return onSubmit
}

/** The control labelled exactly `label`, with or without the required `*`. */
function control(label: string) {
  return screen.getByLabelText(new RegExp(`^${label}[*]?$`))
}

function type(label: string, value: string) {
  const input = control(label)
  fireEvent.change(input, {
    target: {
      value
    }
  })
  fireEvent.blur(input)
}

function save() {
  fireEvent.click(
    screen.getByRole('button', {
      name: 'Spara'
    })
  )
}

afterEach(cleanup)

describe('wholeNumberError', () => {
  const range = {
    min: 1,
    max: 10
  }

  it('accepts whole numbers in range', () => {
    expect(wholeNumberError('5', range)).toBeUndefined()
    expect(wholeNumberError(' 10 ', range)).toBeUndefined()
  })

  it('rejects out of range, decimals and text', () => {
    expect(wholeNumberError('0', range)).toMatch('mellan 1 och 10')
    expect(wholeNumberError('2.5', range)).toMatch('heltal')
    expect(wholeNumberError('abc', range)).toMatch('heltal')
  })

  it('requires a value unless optional', () => {
    expect(wholeNumberError('', range)).toBe('Fyll i ett värde.')
    expect(wholeNumberError('', range, true)).toBeUndefined()
  })
})

describe('SettingsForm', () => {
  it('shows the defaults', () => {
    renderForm()
    expect(control('Samma protein')).toHaveProperty('value', '7')
    expect(control('Samma proteinfamilj')).toHaveProperty('value', '2')
    expect(control('Samma recept')).toHaveProperty('value', '14')
    expect(control('Packtolerans')).toHaveProperty('value', '20')
    expect(control('Måndag')).toHaveProperty('value', '')
  })

  it('saves typed values as numbers, and empty cooking time as no limit', async () => {
    const onSubmit = renderForm()
    type('Tisdag', '30')
    type('Samma recept', '21')
    fireEvent.change(control('Storhandling'), {
      target: {
        value: 'sunday'
      }
    })
    fireEvent.click(
      screen.getByRole('checkbox', {
        name: /Laga dubbelt av restvänliga recept/
      })
    )
    save()

    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1))
    expect(onSubmit).toHaveBeenCalledWith({
      ...DEFAULT_SETTINGS,
      maxCookingMinutes: {
        ...DEFAULT_SETTINGS.maxCookingMinutes,
        tuesday: 30
      },
      recipeGapDays: 21,
      bigShoppingDay: 'sunday',
      alwaysMakeLeftovers: true
    })
  })

  it('blocks saving and explains invalid values', async () => {
    const onSubmit = renderForm()
    type('Portioner', '0')
    save()

    expect(
      await screen.findByText('Ange ett heltal mellan 1 och 20.')
    ).toBeTruthy()
    expect(onSubmit).not.toHaveBeenCalled()
  })
})
