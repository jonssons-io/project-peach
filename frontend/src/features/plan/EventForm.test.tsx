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
import { EventForm } from './EventForm'
import { eventKindLabel } from './events'
import type { PlanEvent, PlanEventInput } from './events-api'
import { weekdayPlural } from './slot-rules'

afterEach(cleanup)

const DATE = '2026-12-18'

/** Matches an accessible name that contains or starts with the text. */
const containing = (text: string) => (name: string) => name.includes(text)
const startingWith = (text: string) => (name: string) => name.startsWith(text)

function renderForm(
  props: {
    event?: PlanEvent
    events?: PlanEvent[]
    sourceDays?: {
      date: string
      label: string
    }[]
    freezerMeals?: {
      id: string
      label: string
    }[]
    tags?: string[]
    onDelete?: () => void
    normalMaxMinutes?: number | null
  } = {}
) {
  const onSubmit = vi
    .fn<(input: PlanEventInput) => Promise<void>>()
    .mockResolvedValue()
  render(
    <EventForm
      date={DATE}
      event={props.event}
      events={props.events ?? []}
      sourceDays={
        props.sourceDays ?? [
          {
            date: '2026-12-16',
            label: 'Ons 16 dec · Tacos'
          },
          {
            date: '2026-12-17',
            label: 'Tor 17 dec · Lasagne'
          }
        ]
      }
      freezerMeals={
        props.freezerMeals ?? [
          {
            id: 'm1',
            label: 'Köttfärssås · 2 port.'
          },
          {
            id: 'm2',
            label: 'Köttfärssås · 4 port.'
          }
        ]
      }
      tags={
        props.tags ?? [
          'Fest'
        ]
      }
      defaultServings={4}
      normalMaxMinutes={props.normalMaxMinutes}
      onSubmit={onSubmit}
      onCancel={() => {}}
      onDelete={props.onDelete}
    />
  )
  return onSubmit
}

describe('EventForm', () => {
  it('starts a time limit from the day’s normal one, to adjust up or down (#67)', () => {
    renderForm({
      normalMaxMinutes: 45
    })
    fireEvent.click(
      screen.getByRole('radio', {
        name: containing(eventKindLabel('limitedTime'))
      })
    )
    expect(
      (
        screen.getByRole('textbox', {
          name: tk('planForms.eventForm.maxMinutesLabel')
        }) as HTMLInputElement
      ).value
    ).toBe('45')
    expect(
      screen.getByText(
        tk('planForms.eventForm.maxMinutesHelpNormal', {
          minutes: 45,
          weekdays: weekdayPlural(DATE)
        })
      )
    ).toBeTruthy()
  })

  it('adds a day without cooking, blocked beside a time limit with a reason (#342)', async () => {
    const onSubmit = renderForm()
    const option = () =>
      screen.getByRole('radio', {
        name: startingWith(eventKindLabel('noCooking'))
      }) as HTMLInputElement
    fireEvent.click(option())
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('common.add')
      })
    )
    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith({
        kind: 'noCooking',
        date: DATE,
        note: null
      })
    )
    cleanup()
    renderForm({
      events: [
        {
          id: 'e1',
          kind: 'limitedTime',
          date: DATE,
          maxMinutes: 20,
          note: null
        }
      ]
    })
    expect(option().disabled).toBe(true)
    expect(
      screen.getAllByText(
        tk('plan.events.blocked.cannotCombineWith', {
          kind: tk('plan.events.kindInSentence.limitedTime')
        })
      ).length
    ).toBeGreaterThan(0)
  })

  it('adds more servings, starting from two above the default', async () => {
    const onSubmit = renderForm()
    fireEvent.click(
      screen.getByRole('radio', {
        name: containing(eventKindLabel('moreServings'))
      })
    )
    const servings = screen.getByRole('textbox', {
      name: tk('planForms.eventForm.servingsLabel')
    }) as HTMLInputElement
    expect(servings.value).toBe('6')
    fireEvent.change(servings, {
      target: {
        value: '8'
      }
    })
    fireEvent.change(
      screen.getByRole('textbox', {
        name: tk('planForms.eventForm.noteLabel')
      }),
      {
        target: {
          value: 'Mormor kommer'
        }
      }
    )
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('common.add')
      })
    )
    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith({
        date: DATE,
        kind: 'moreServings',
        servings: 8,
        note: 'Mormor kommer'
      })
    )
  })

  it('asks for a kind, and refuses a bad number', async () => {
    const onSubmit = renderForm()
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('common.add')
      })
    )
    expect(
      await screen.findByText(tk('planForms.eventForm.kindMissing'))
    ).toBeTruthy()

    fireEvent.click(
      screen.getByRole('radio', {
        name: containing(eventKindLabel('limitedTime'))
      })
    )
    fireEvent.change(
      screen.getByRole('textbox', {
        name: tk('planForms.eventForm.maxMinutesLabel')
      }),
      {
        target: {
          value: '0'
        }
      }
    )
    expect(
      await screen.findByText(
        tk('planForms.eventForm.wholeNumber', {
          min: 1,
          max: 600
        })
      )
    ).toBeTruthy()

    // Another kind isn't blocked by the hidden field's error.
    fireEvent.click(
      screen.getByRole('radio', {
        name: containing(eventKindLabel('noDinner'))
      })
    )
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('common.add')
      })
    )
    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith({
        date: DATE,
        kind: 'noDinner',
        note: null
      })
    )
  })

  it('disables kinds the day can’t take', () => {
    renderForm({
      events: [
        {
          id: 'e1',
          date: DATE,
          kind: 'needLeftovers',
          source: {
            from: 'day',
            date: '2026-12-17'
          },
          note: null
        }
      ],
      tags: []
    })
    const radio = (name: (name: string) => boolean) =>
      (
        screen.getByRole('radio', {
          name
        }) as HTMLInputElement
      ).disabled
    expect(radio(containing(eventKindLabel('moreServings')))).toBe(false)
    expect(radio(startingWith(eventKindLabel('needLeftovers')))).toBe(true)
    expect(radio(containing(eventKindLabel('special')))).toBe(true)
    expect(radio(containing(eventKindLabel('noDinner')))).toBe(true)
  })

  it('takes leftovers from the day before, or another day', async () => {
    const onSubmit = renderForm()
    fireEvent.click(
      screen.getByRole('radio', {
        name: startingWith(eventKindLabel('needLeftovers'))
      })
    )
    const day = screen.getByRole('combobox', {
      name: tk('planForms.eventForm.sourceDateLabel')
    }) as HTMLSelectElement
    expect(day.value).toBe('2026-12-17')
    fireEvent.change(day, {
      target: {
        value: '2026-12-16'
      }
    })
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('common.add')
      })
    )
    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith({
        date: DATE,
        kind: 'needLeftovers',
        source: {
          from: 'day',
          date: '2026-12-16'
        },
        note: null
      })
    )
  })

  it('takes leftovers from boxes in the freezer', async () => {
    const onSubmit = renderForm()
    fireEvent.click(
      screen.getByRole('radio', {
        name: startingWith(eventKindLabel('needLeftovers'))
      })
    )
    fireEvent.click(
      screen.getByRole('radio', {
        name: startingWith(tk('planForms.eventForm.sourceFreezer'))
      })
    )
    const save = screen.getByRole('button', {
      name: tk('common.add')
    })
    fireEvent.click(save)
    expect(
      await screen.findByText(tk('planForms.eventForm.mealsMissing'))
    ).toBeTruthy()
    fireEvent.click(
      screen.getByRole('checkbox', {
        name: /2 port/
      })
    )
    fireEvent.click(
      screen.getByRole('checkbox', {
        name: /4 port/
      })
    )
    fireEvent.click(save)
    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith({
        date: DATE,
        kind: 'needLeftovers',
        source: {
          from: 'freezer',
          mealIds: [
            'm1',
            'm2'
          ]
        },
        note: null
      })
    )
  })

  it('disables the freezer on a day with more servings', () => {
    renderForm({
      events: [
        {
          id: 'e1',
          date: DATE,
          kind: 'moreServings',
          servings: 8,
          note: null
        }
      ]
    })
    fireEvent.click(
      screen.getByRole('radio', {
        name: startingWith(eventKindLabel('needLeftovers'))
      })
    )
    expect(
      (
        screen.getByRole('radio', {
          name: startingWith(tk('planForms.eventForm.sourceFreezer'))
        }) as HTMLInputElement
      ).disabled
    ).toBe(true)
  })

  it('changes and removes an event', async () => {
    const onDelete = vi.fn()
    const onSubmit = renderForm({
      event: {
        id: 'e1',
        date: DATE,
        kind: 'special',
        tag: 'Fest',
        note: null
      },
      onDelete
    })
    expect(
      (
        screen.getByRole('combobox', {
          name: tk('planForms.eventForm.tagLabel')
        }) as HTMLSelectElement
      ).value
    ).toBe('Fest')
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('common.remove')
      })
    )
    expect(onDelete).toHaveBeenCalled()
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('common.save')
      })
    )
    await waitFor(() =>
      expect(onSubmit).toHaveBeenCalledWith({
        date: DATE,
        kind: 'special',
        tag: 'Fest',
        note: null
      })
    )
  })
})
