// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { type DinnerCalendar, eventColorName } from '@/features/calendar/api'
import { seedCalendars } from '@/features/calendar/mock-api'
import { tk } from '@/test/tk'
import { type CalendarContext, SettingsForm } from './SettingsDrawer'
import { DEFAULT_SETTINGS, type HouseholdSettings } from './settings'

afterEach(cleanup)

function context(overrides: Partial<CalendarContext> = {}): CalendarContext {
  return {
    access: {
      granted: true,
      connect: vi.fn(async () => undefined),
      connecting: false,
      failed: false
    },
    calendars: seedCalendars(),
    calendarsFailed: false,
    currentUserId: 'user-me',
    memberName: (userId) => (userId === 'user-anna' ? 'Anna' : undefined),
    ...overrides
  }
}

function renderForm(
  calendar: CalendarContext,
  dinnerCalendar: DinnerCalendar | null = null
) {
  const onSubmit = vi.fn(async (_values: HouseholdSettings) => undefined)
  render(
    <SettingsForm
      initial={{
        ...DEFAULT_SETTINGS,
        dinnerCalendar
      }}
      onSubmit={onSubmit}
      onCancel={() => undefined}
      calendar={calendar}
    />
  )
  return onSubmit
}

function save() {
  fireEvent.click(
    screen.getByRole('button', {
      name: tk('common.save')
    })
  )
}

const annasCalendar: DinnerCalendar = {
  calendarId: 'familjen@group.calendar.google.com',
  calendarName: 'Familjen',
  colorId: '2',
  connectedByUserId: 'user-anna'
}

describe('SettingsForm, Google Kalender (#83)', () => {
  it('asks a member without access to connect first', () => {
    const calendar = context({
      access: {
        granted: false,
        connect: vi.fn(async () => undefined),
        connecting: false,
        failed: false
      },
      calendars: undefined
    })
    renderForm(calendar)
    expect(screen.queryByLabelText('Kalender')).toBeNull()
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('settings.calendar.connect')
      })
    )
    expect(calendar.access.connect).toHaveBeenCalledTimes(1)
  })

  it('saves a picked calendar, in Mandarin unless another colour is picked', async () => {
    const onSubmit = renderForm(context())
    fireEvent.change(screen.getByLabelText(tk('settings.calendar.label')), {
      target: {
        value: 'mat@group.calendar.google.com'
      }
    })
    expect(
      (
        screen.getByRole('radio', {
          name: eventColorName('6')
        }) as HTMLInputElement
      ).checked
    ).toBe(true)
    save()

    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1))
    expect(onSubmit.mock.calls[0][0].dinnerCalendar).toEqual({
      calendarId: 'mat@group.calendar.google.com',
      calendarName: 'Mat',
      colorId: '6',
      connectedByUserId: 'user-me'
    })
  })

  it('keeps who connected the calendar when only the colour changes', async () => {
    const onSubmit = renderForm(
      context({
        access: {
          granted: false,
          connect: vi.fn(async () => undefined),
          connecting: false,
          failed: false
        },
        calendars: undefined
      }),
      annasCalendar
    )
    expect(
      screen.getByText(
        tk('settings.calendar.connectedBy', {
          name: 'Anna'
        })
      )
    ).toBeTruthy()
    fireEvent.click(
      screen.getByRole('radio', {
        name: eventColorName('11')
      })
    )
    save()

    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1))
    expect(onSubmit.mock.calls[0][0].dinnerCalendar).toEqual({
      ...annasCalendar,
      colorId: '11'
    })
  })

  it('stops syncing with Ingen synk', async () => {
    const onSubmit = renderForm(context(), annasCalendar)
    fireEvent.change(screen.getByLabelText(tk('settings.calendar.label')), {
      target: {
        value: ''
      }
    })
    expect(
      screen.queryByRole('radio', {
        name: eventColorName('11')
      })
    ).toBeNull()
    save()

    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1))
    expect(onSubmit.mock.calls[0][0].dinnerCalendar).toBeNull()
  })
})
