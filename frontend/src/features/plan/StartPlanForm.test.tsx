// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor
} from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { tk } from '@/test/tk'
import type { Plan, PlanLengthSuggestion, StartPlanBody } from './api'
import { daysOf, formatDay, formatPeriod } from './dates'
import {
  defaultPeriod,
  firstDayError,
  lastDayError,
  StartPlanForm
} from './StartPlanForm'

const TODAY = '2026-12-08'

afterEach(cleanup)

function renderForm(
  period?: StartPlanBody,
  confirmed?: Plan | null,
  suggestion?: PlanLengthSuggestion | null
) {
  const onSubmit = vi
    .fn<(value: StartPlanBody) => Promise<void>>()
    .mockResolvedValue()
  render(
    <StartPlanForm
      today={TODAY}
      period={period}
      confirmed={confirmed}
      suggestion={suggestion}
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
      keepLaterDinners: true,
      keepHandAddedDinners: true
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
        keepLaterDinners: true,
        keepHandAddedDinners: true
      })
    )
  })

  it('keeps the length when the first day moves', () => {
    renderForm({
      firstDay: '2026-12-09',
      lastDay: '2026-12-10',
      keepLaterDinners: true,
      keepHandAddedDinners: true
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

  describe('with a plan length suggestion (#75)', () => {
    const lastDay = () =>
      (
        screen.getByLabelText(tk('planForms.startPlanForm.lastDayLabel'), {
          exact: false
        }) as HTMLInputElement
      ).value
    const suggestionButton = (count: number) =>
      screen.queryByRole('button', {
        name: tk('planForms.startPlanForm.useSuggestion', {
          count
        })
      })

    it('prefills a new plan with a suggestion of a week or more', async () => {
      const onSubmit = renderForm(undefined, null, {
        freezerDinners: 10,
        days: 10
      })
      expect(
        screen.getByText(
          tk('planForms.startPlanForm.freezerCovers', {
            count: 10
          })
        )
      ).toBeTruthy()
      expect(lastDay()).toBe('2026-12-18')
      // Nothing to accept: the period already is the suggestion.
      expect(suggestionButton(10)).toBeNull()

      fireEvent.click(
        screen.getByRole('button', {
          name: tk('planForms.startPlanForm.submit')
        })
      )
      await waitFor(() =>
        expect(onSubmit).toHaveBeenCalledWith({
          firstDay: '2026-12-09',
          lastDay: '2026-12-18',
          keepLaterDinners: true,
          keepHandAddedDinners: true
        })
      )
    })

    it('goes back to the suggestion after choosing another period', () => {
      renderForm(undefined, null, {
        freezerDinners: 50,
        days: 42
      })
      expect(lastDay()).toBe('2027-01-19')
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
      fireEvent.click(suggestionButton(42) as HTMLElement)
      expect(lastDay()).toBe('2027-01-19')
    })

    it('keeps two weeks for a shorter suggestion, and offers it', () => {
      renderForm(undefined, null, {
        freezerDinners: 6,
        days: 6
      })
      expect(
        screen.getByText(
          tk('planForms.startPlanForm.freezerCovers', {
            count: 6
          })
        )
      ).toBeTruthy()
      expect(lastDay()).toBe('2026-12-22')

      fireEvent.click(suggestionButton(6) as HTMLElement)
      expect(lastDay()).toBe('2026-12-14')
      expect(suggestionButton(6)).toBeNull()
    })

    it('says nothing when the freezer covers no dinner', () => {
      renderForm(undefined, null, {
        freezerDinners: 0,
        days: null
      })
      expect(lastDay()).toBe('2026-12-22')
      expect(
        screen.queryByText(tk('planForms.startPlanForm.freezerCoversHelp'))
      ).toBeNull()
    })

    it("leaves a draft's period alone, and offers the suggestion", () => {
      renderForm(
        {
          firstDay: '2026-12-09',
          lastDay: '2026-12-10',
          keepLaterDinners: true,
          keepHandAddedDinners: true
        },
        null,
        {
          freezerDinners: 10,
          days: 10
        }
      )
      expect(lastDay()).toBe('2026-12-10')
      expect(suggestionButton(10)).toBeTruthy()
    })
  })

  describe('with a confirmed plan (#85)', () => {
    // The dates below are fixed, and a period is counted from today, so the
    // clock is held before them.
    beforeEach(() => {
      vi.useFakeTimers({
        toFake: [
          'Date'
        ],
        now: new Date('2026-12-17T12:00:00')
      })
    })

    afterEach(() => {
      vi.useRealTimers()
    })

    const current: Plan = {
      id: 'current',
      firstDay: '2026-12-01',
      lastDay: '2026-12-22',
      status: 'active',
      keepLaterDinners: null,
      keepHandAddedDinners: null,
      days: daysOf('2026-12-01', '2026-12-22').map((date) => ({
        date,
        dinner: null,
        noSuitableOption: null,
        brokenRules: [],
        swapDates: []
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

describe('StartPlanForm hand-added dinners (#136)', () => {
  const planned = daysOf('2026-12-20', '2026-12-21').map((date) => ({
    date,
    dinner: {
      recipeId: 'r',
      recipeName: 'Recept',
      servings: 4,
      leftoversOf: null,
      fromFreezer: [],
      packs: [],
      sides: [],
      extra: null
    },
    noSuitableOption: null,
    brokenRules: [],
    swapDates: []
  }))
  const period = {
    firstDay: '2026-12-09',
    lastDay: '2026-12-20',
    keepLaterDinners: true
  }
  const keepLabel = tk('planForms.startPlanForm.keepHandAdded', {
    count: 1
  })
  const replaces = tk('planForms.startPlanForm.replacesHandAdded', {
    count: 1
  })

  function renderWith(inPeriod: typeof planned) {
    const onSubmit = vi
      .fn<(value: StartPlanBody) => Promise<void>>()
      .mockResolvedValue()
    render(
      <StartPlanForm
        today={TODAY}
        period={period}
        planned={inPeriod}
        onSubmit={onSubmit}
        onCancel={() => {}}
      />
    )
    return onSubmit
  }

  it('asks to keep the dinners added by hand inside the period, checked by default', async () => {
    const onSubmit = renderWith(planned)
    const box = screen.getByRole('checkbox', {
      name: keepLabel
    }) as HTMLInputElement
    expect(box.checked).toBe(true)
    expect(screen.queryByText(replaces)).toBeNull()
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('planForms.startPlanForm.submit')
      })
    )
    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith({
        ...period,
        keepHandAddedDinners: true
      })
    )
  })

  it('warns that unchecked dinners are replaced, and sends the choice', async () => {
    const onSubmit = renderWith(planned)
    fireEvent.click(
      screen.getByRole('checkbox', {
        name: keepLabel
      })
    )
    expect(screen.getByText(replaces)).toBeTruthy()
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('planForms.startPlanForm.submit')
      })
    )
    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith({
        ...period,
        keepHandAddedDinners: false
      })
    )
  })

  it('asks nothing and keeps them (true) when no dinner was added by hand', async () => {
    const onSubmit = renderWith([])
    expect(
      screen.queryByRole('checkbox', {
        name: keepLabel
      })
    ).toBeNull()
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('planForms.startPlanForm.submit')
      })
    )
    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith({
        ...period,
        keepHandAddedDinners: true
      })
    )
  })
})
