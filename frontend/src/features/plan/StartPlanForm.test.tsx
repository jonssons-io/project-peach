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
import type { Plan, StartPlanBody } from './api'
import { daysOf, formatDay, formatPeriod } from './dates'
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
    expect(firstDayError('2026-12-07', TODAY)).toBe(
      tk('planForms.startPlanForm.firstDayTooEarly', {
        today: formatDay(TODAY)
      })
    )
    expect(firstDayError(TODAY, TODAY)).toBeUndefined()
    expect(lastDayError('2026-12-08', '2026-12-09')).toBe(
      tk('planForms.startPlanForm.lastDayBeforeFirst')
    )
    expect(lastDayError('2027-01-19', '2026-12-09')).toBeUndefined()
    expect(lastDayError('2027-01-20', '2026-12-09')).toBe(
      tk('planForms.startPlanForm.lastDayTooLate', {
        max: 42,
        day: formatDay('2027-01-19')
      })
    )
    expect(lastDayError('', '2026-12-09')).toBe(
      tk('planForms.startPlanForm.lastDayMissing')
    )
  })

  it('shows the length and submits the period', async () => {
    const onSubmit = renderForm()
    expect(
      screen.getByText(
        tk('planForms.startPlanForm.length', {
          count: 14
        })
      )
    ).toBeTruthy()

    fireEvent.change(
      screen.getByLabelText(tk('planForms.startPlanForm.lastDayLabel'), {
        exact: false
      }),
      {
        target: {
          value: '2026-12-15'
        }
      }
    )
    expect(
      screen.getByText(
        tk('planForms.startPlanForm.length', {
          count: 7
        })
      )
    ).toBeTruthy()

    fireEvent.click(
      screen.getByRole('button', {
        name: tk('planForms.startPlanForm.submit')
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
    fireEvent.change(
      screen.getByLabelText(tk('planForms.startPlanForm.firstDayLabel'), {
        exact: false
      }),
      {
        target: {
          value: '2026-12-12'
        }
      }
    )
    expect(
      (
        screen.getByLabelText(tk('planForms.startPlanForm.lastDayLabel'), {
          exact: false
        }) as HTMLInputElement
      ).value
    ).toBe('2026-12-13')
    expect(
      screen.getByText(
        tk('planForms.startPlanForm.length', {
          count: 2
        })
      )
    ).toBeTruthy()
  })

  it('refuses a last day before the first', async () => {
    const onSubmit = renderForm()
    fireEvent.change(
      screen.getByLabelText(tk('planForms.startPlanForm.lastDayLabel'), {
        exact: false
      }),
      {
        target: {
          value: '2026-12-08'
        }
      }
    )
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('planForms.startPlanForm.submit')
      })
    )
    expect(
      await screen.findByText(tk('planForms.startPlanForm.lastDayBeforeFirst'))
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
        (
          screen.getByLabelText(tk('planForms.startPlanForm.firstDayLabel'), {
            exact: false
          }) as HTMLInputElement
        ).value
      ).toBe('2026-12-23')
      expect(screen.queryByRole('status')).toBeNull()
    })

    it('says what an overlapping period overwrites, keeping later dinners', () => {
      renderForm(undefined, current)
      fireEvent.change(
        screen.getByLabelText(tk('planForms.startPlanForm.firstDayLabel'), {
          exact: false
        }),
        {
          target: {
            value: '2026-12-18'
          }
        }
      )
      fireEvent.change(
        screen.getByLabelText(tk('planForms.startPlanForm.lastDayLabel'), {
          exact: false
        }),
        {
          target: {
            value: '2026-12-19'
          }
        }
      )
      const keep = screen.getByLabelText(
        tk('planForms.startPlanForm.keepLater', {
          period: formatPeriod('2026-12-20', '2026-12-22')
        })
      ) as HTMLInputElement
      expect(keep.checked).toBe(true)
      expect(screen.getByRole('status').textContent).toBe(
        tk('planForms.startPlanForm.overwrites', {
          period: formatPeriod('2026-12-18', '2026-12-19')
        })
      )

      fireEvent.click(keep)
      expect(screen.getByRole('status').textContent).toBe(
        tk('planForms.startPlanForm.overwritesAndRemovesLater', {
          firstDay: formatDay('2026-12-18'),
          lastDay: formatDay('2026-12-19')
        })
      )
    })

    it('has no checkbox when the new plan runs past the old one', () => {
      renderForm(undefined, current)
      fireEvent.change(
        screen.getByLabelText(tk('planForms.startPlanForm.firstDayLabel'), {
          exact: false
        }),
        {
          target: {
            value: '2026-12-20'
          }
        }
      )
      expect(
        screen.queryByLabelText(tk('planForms.startPlanForm.keepLater'), {
          exact: false
        })
      ).toBeNull()
      expect(screen.getByRole('status').textContent).toBe(
        tk('planForms.startPlanForm.overwrites', {
          period: formatPeriod('2026-12-20', '2026-12-22')
        })
      )
    })
  })
})
