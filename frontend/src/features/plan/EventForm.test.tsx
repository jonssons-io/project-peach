// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { EventForm } from './EventForm'
import type { PlanEvent, PlanEventInput } from './events-api'

afterEach(cleanup)

const DATE = '2026-12-18'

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
        name: /Tidsgräns/
      })
    )
    expect(
      (
        screen.getByRole('textbox', {
          name: 'Längsta tillagningstid'
        }) as HTMLInputElement
      ).value
    ).toBe('45')
    expect(screen.getByText(/^Vanligtvis 45 min på /)).toBeTruthy()
  })

  it('adds more servings, starting from two above the default', async () => {
    const onSubmit = renderForm()
    fireEvent.click(
      screen.getByRole('radio', {
        name: /Fler portioner/
      })
    )
    const servings = screen.getByRole('textbox', {
      name: 'Antal portioner'
    }) as HTMLInputElement
    expect(servings.value).toBe('6')
    fireEvent.change(servings, {
      target: {
        value: '8'
      }
    })
    fireEvent.change(
      screen.getByRole('textbox', {
        name: 'Anteckning'
      }),
      {
        target: {
          value: 'Mormor kommer'
        }
      }
    )
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Lägg till'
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
        name: 'Lägg till'
      })
    )
    expect(
      await screen.findByText('Välj vad som händer den här dagen.')
    ).toBeTruthy()

    fireEvent.click(
      screen.getByRole('radio', {
        name: /Tidsgräns/
      })
    )
    fireEvent.change(
      screen.getByRole('textbox', {
        name: 'Längsta tillagningstid'
      }),
      {
        target: {
          value: '0'
        }
      }
    )
    expect(
      await screen.findByText('Skriv ett heltal från 1 till 600.')
    ).toBeTruthy()

    // Another kind isn't blocked by the hidden field's error.
    fireEvent.click(
      screen.getByRole('radio', {
        name: /Ingen middag/
      })
    )
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Lägg till'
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
    const radio = (name: RegExp) =>
      (
        screen.getByRole('radio', {
          name
        }) as HTMLInputElement
      ).disabled
    expect(radio(/Fler portioner/)).toBe(false)
    expect(radio(/^Rester/)).toBe(true)
    expect(radio(/Specialmiddag/)).toBe(true)
    expect(radio(/Ingen middag/)).toBe(true)
  })

  it('takes leftovers from the day before, or another day', async () => {
    const onSubmit = renderForm()
    fireEvent.click(
      screen.getByRole('radio', {
        name: /^Rester/
      })
    )
    const day = screen.getByRole('combobox', {
      name: 'Dag'
    }) as HTMLSelectElement
    expect(day.value).toBe('2026-12-17')
    fireEvent.change(day, {
      target: {
        value: '2026-12-16'
      }
    })
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Lägg till'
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
        name: /^Rester/
      })
    )
    fireEvent.click(
      screen.getByRole('radio', {
        name: /^Frysen/
      })
    )
    const save = screen.getByRole('button', {
      name: 'Lägg till'
    })
    fireEvent.click(save)
    expect(await screen.findByText('Välj minst en matlåda.')).toBeTruthy()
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
        name: /^Rester/
      })
    )
    expect(
      (
        screen.getByRole('radio', {
          name: /^Frysen/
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
          name: 'Specialtagg'
        }) as HTMLSelectElement
      ).value
    ).toBe('Fest')
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Ta bort'
      })
    )
    expect(onDelete).toHaveBeenCalled()
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Spara'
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
