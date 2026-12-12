// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Plan, StartPlanBody } from './api'
import { daysOf } from './dates'
import {
  defaultPeriod,
  firstDayError,
  lastDayError,
  StartPlanForm
} from './StartPlanForm'

const TODAY = '2026-12-08'

afterEach(cleanup)

function renderForm(period?: StartPlanBody, confirmed?: Plan | null) {
  const onSubmit = vi
    .fn<(value: StartPlanBody) => Promise<void>>()
    .mockResolvedValue()
  render(
    <StartPlanForm
      today={TODAY}
      period={period}
      confirmed={confirmed}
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
      lastDay: '2026-12-22',
      keepLaterDinners: true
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
        lastDay: '2026-12-15',
        keepLaterDinners: true
      })
    )
  })

  it('keeps the length when the first day moves', () => {
    renderForm({
      firstDay: '2026-12-09',
      lastDay: '2026-12-10',
      keepLaterDinners: true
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

  describe('with a confirmed plan (#85)', () => {
    const current: Plan = {
      id: 'current',
      firstDay: '2026-12-01',
      lastDay: '2026-12-22',
      status: 'active',
      days: daysOf('2026-12-01', '2026-12-22').map((date) => ({
        date,
        dinner: null,
        noSuitableOption: null,
        brokenRules: []
      }))
    }

    it('starts the day after it by default, with no overlap note', () => {
      renderForm(undefined, current)
      expect(
        (screen.getByLabelText(/Första dagen/) as HTMLInputElement).value
      ).toBe('2026-12-23')
      expect(screen.queryByRole('status')).toBeNull()
    })

    it('says what an overlapping period overwrites, keeping later dinners', () => {
      renderForm(undefined, current)
      fireEvent.change(screen.getByLabelText(/Första dagen/), {
        target: {
          value: '2026-12-18'
        }
      })
      fireEvent.change(screen.getByLabelText(/Sista dagen/), {
        target: {
          value: '2026-12-19'
        }
      })
      const keep = screen.getByLabelText(
        'Behåll planerade middagar 20–22 dec'
      ) as HTMLInputElement
      expect(keep.checked).toBe(true)
      expect(screen.getByRole('status').textContent).toBe(
        'Perioden överlappar med en bekräftad plan. Om ni bekräftar denna plan så kommer all tidigare planering 18–19 dec att skrivas över.'
      )

      fireEvent.click(keep)
      expect(screen.getByRole('status').textContent).toBe(
        'Perioden överlappar med en bekräftad plan. Om ni bekräftar denna plan så kommer all tidigare planering från 18 dec att skrivas över, och planering efter 19 dec kommer att tas bort.'
      )
    })

    it('has no checkbox when the new plan runs past the old one', () => {
      renderForm(undefined, current)
      fireEvent.change(screen.getByLabelText(/Första dagen/), {
        target: {
          value: '2026-12-20'
        }
      })
      expect(screen.queryByLabelText(/Behåll planerade middagar/)).toBeNull()
      expect(screen.getByRole('status').textContent).toBe(
        'Perioden överlappar med en bekräftad plan. Om ni bekräftar denna plan så kommer all tidigare planering 20–22 dec att skrivas över.'
      )
    })
  })
})
