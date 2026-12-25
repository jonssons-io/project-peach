// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { tk } from '@/test/tk'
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
      name: tk('common.save')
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
    const outOfRange = tk('settings.validation.wholeNumber', {
      min: 1,
      max: 10
    })
    expect(wholeNumberError('0', range)).toBe(outOfRange)
    expect(wholeNumberError('2.5', range)).toBe(outOfRange)
    expect(wholeNumberError('abc', range)).toBe(outOfRange)
  })

  it('requires a value unless optional', () => {
    expect(wholeNumberError('', range)).toBe(tk('settings.validation.required'))
    expect(wholeNumberError('', range, true)).toBeUndefined()
  })
})

describe('SettingsForm', () => {
  it('shows the defaults', () => {
    renderForm()
    expect(control(tk('settings.variety.proteinLabel'))).toHaveProperty(
      'value',
      '7'
    )
    expect(control(tk('settings.variety.proteinFamilyLabel'))).toHaveProperty(
      'value',
      '2'
    )
    expect(control(tk('settings.variety.recipeLabel'))).toHaveProperty(
      'value',
      '14'
    )
    expect(control(tk('settings.servings.toleranceLabel'))).toHaveProperty(
      'value',
      '20'
    )
    expect(control(tk('settings.weekdays.monday'))).toHaveProperty('value', '')
  })

  it('saves typed values as numbers, and empty cooking time as no limit', async () => {
    const onSubmit = renderForm()
    type(tk('settings.weekdays.tuesday'), '30')
    type(tk('settings.variety.recipeLabel'), '21')
    fireEvent.change(control(tk('settings.shopping.bigLabel')), {
      target: {
        value: 'sunday'
      }
    })
    fireEvent.click(
      screen.getByRole('checkbox', {
        name: new RegExp(tk('settings.servings.leftoversLabel'))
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
    type(tk('settings.servings.defaultLabel'), '0')
    save()

    expect(
      await screen.findByText(
        tk('settings.validation.wholeNumber', {
          min: 1,
          max: 20
        })
      )
    ).toBeTruthy()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  it('saves the favourite gap, 14 to start with and 0 allowed (#330)', async () => {
    const onSubmit = renderForm()
    const label = tk('settings.variety.favouriteLabel')
    expect(control(label)).toHaveProperty('value', '14')
    type(label, '366')
    expect(
      await screen.findByText(
        tk('settings.validation.wholeNumber', {
          min: 0,
          max: 365
        })
      )
    ).toBeTruthy()
    type(label, '0')
    save()
    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith({
        ...DEFAULT_SETTINGS,
        favouriteRecipeGapDays: 0
      })
    )
  })
})
