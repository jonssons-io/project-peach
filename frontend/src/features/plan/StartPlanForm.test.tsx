// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { PlanPeriod } from './api'
import {
  defaultPeriod,
  firstDayError,
  lastDayError,
  StartPlanForm
} from './StartPlanForm'

const TODAY = '2026-12-08'

afterEach(cleanup)

function renderForm(period?: PlanPeriod) {
  const onSubmit = vi
    .fn<(value: PlanPeriod) => Promise<void>>()
    .mockResolvedValue()
  render(
    <StartPlanForm
      today={TODAY}
      period={period}
      onSubmit={onSubmit}
      onCancel={() => {}}
    />
  )
  return onSubmit
}

describe('StartPlanForm', () => {
  it('defaults to two weeks from tomorrow', () => {
    expect(defaultPeriod(TODAY)).toEqual({
      firstDay: '2026-12-09',
      lastDay: '2026-12-22'
    })
  })

  it('checks the first and last day', () => {
    expect(firstDayError('2026-12-07', TODAY)).toMatch('idag')
    expect(firstDayError(TODAY, TODAY)).toBeUndefined()
    expect(lastDayError('2026-12-08', '2026-12-09')).toMatch('första dagen')
    expect(lastDayError('2027-01-19', '2026-12-09')).toBeUndefined()
    expect(lastDayError('2027-01-20', '2026-12-09')).toMatch('högst 42')
    expect(lastDayError('', '2026-12-09')).toBe('Välj sista dagen.')
  })

  it('shows the length and submits the period', async () => {
    const onSubmit = renderForm()
    expect(screen.getByText('Planen blir 14 dagar')).toBeTruthy()

    fireEvent.change(screen.getByLabelText(/Sista dagen/), {
      target: {
        value: '2026-12-15'
      }
    })
    expect(screen.getByText('Planen blir 7 dagar')).toBeTruthy()

    fireEvent.click(
      screen.getByRole('button', {
        name: 'Föreslå plan'
      })
    )
    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith({
        firstDay: '2026-12-09',
        lastDay: '2026-12-15'
      })
    )
  })

  it('keeps the length when the first day moves', () => {
    renderForm({
      firstDay: '2026-12-09',
      lastDay: '2026-12-10'
    })
    fireEvent.change(screen.getByLabelText(/Första dagen/), {
      target: {
        value: '2026-12-12'
      }
    })
    expect(
      (screen.getByLabelText(/Sista dagen/) as HTMLInputElement).value
    ).toBe('2026-12-13')
    expect(screen.getByText('Planen blir 2 dagar')).toBeTruthy()
  })

  it('refuses a last day before the first', async () => {
    const onSubmit = renderForm()
    fireEvent.change(screen.getByLabelText(/Sista dagen/), {
      target: {
        value: '2026-12-08'
      }
    })
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Föreslå plan'
      })
    )
    expect(
      await screen.findByText('Välj samma dag som första dagen eller senare.')
    ).toBeTruthy()
    expect(onSubmit).not.toHaveBeenCalled()
  })
})
