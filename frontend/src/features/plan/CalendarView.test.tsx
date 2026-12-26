// @vitest-environment jsdom
import { QueryClientProvider } from '@tanstack/react-query'
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor
} from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { REC_KOTTFARSSAS } from '@/api/mock-ids'
import { seedRecipes } from '@/features/recipes/mock-api'
import { createQueryClient } from '@/integrations/tanstack-query/root-provider'
import { type MockBackend, serveMockBackend } from '@/test/mock-backend'
import { tk } from '@/test/tk'
import { CalendarView } from './CalendarView'
import { DaysWeeks } from './DaysWeeks'
import { formatMonth, formatWeekdayAndDay } from './dates'
import type { PlanEvent, PlanEventInput } from './events-api'

let backend: MockBackend

vi.mock('@tanstack/react-router', () => ({
  Link: ({
    children,
    params
  }: {
    children: ReactNode
    params: {
      recipeId: string
    }
  }) => <a href={`/recipes/${params.recipeId}`}>{children}</a>
}))

// The condition drawer reads the household's settings.
vi.mock('@clerk/react', () => ({
  useOrganization: () => ({
    organization: null
  })
}))

// The picker has its own tests; here it only says it was opened.
vi.mock('./SlotPickerDrawer', () => ({
  SlotPickerDrawer: ({
    open,
    date,
    title
  }: {
    open: boolean
    date?: string
    title?: string
  }) =>
    open ? (
      <div data-testid="picker">
        <span>{date}</span>
        <span>{title}</span>
      </div>
    ) : null
}))

const recipes = seedRecipes()
const kottfars = recipes.find((r) => r.id === REC_KOTTFARSSAS)

/** A dinner added by hand on `date`, as of `today`: days before today take none. */
async function handAdd(date: string, today = new Date(2026, 11, 13, 12)) {
  vi.setSystemTime(today)
  await backend.send('PUT', `/api/v1/plans/days/${date}/dinner`, {
    recipeId: REC_KOTTFARSSAS
  })
  vi.setSystemTime(new Date(2026, 11, 13, 12))
}

const menuLabel = (date: string) =>
  tk('planWeeks.menu.label', {
    day: formatWeekdayAndDay(date)
  })
/** Matches a text that starts with the key, whatever its values. */
const startsWithKey = (key: string) =>
  new RegExp(`^${key.replaceAll('.', '\\.')}`)

function renderWith(ui: ReactNode) {
  const queryClient = createQueryClient()
  return render(
    <QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>
  )
}

describe('CalendarView (#136)', () => {
  beforeEach(async () => {
    vi.useFakeTimers({
      toFake: [
        'Date'
      ]
    })
    // A Sunday in the middle of the month.
    vi.setSystemTime(new Date(2026, 11, 13, 12))
    backend = await serveMockBackend()
  })
  afterEach(() => {
    cleanup()
    vi.useRealTimers()
  })

  it('opens on the current month and reads it from its first to its last day', async () => {
    renderWith(<CalendarView recipes={recipes} />)
    expect(
      screen.getByRole('heading', {
        name: formatMonth('2026-12')
      })
    ).toBeTruthy()
    await waitFor(() =>
      expect(backend.requests).toContain(
        'GET /api/v1/plans/days?from=2026-12-01&to=2026-12-31'
      )
    )
  })

  it('shows a planned day with the plan view’s day card', async () => {
    await handAdd('2026-12-20')
    renderWith(<CalendarView recipes={recipes} />)
    expect(await screen.findByText(kottfars?.name ?? '')).toBeTruthy()
    expect(
      screen.getByRole('button', {
        name: menuLabel('2026-12-20')
      })
    ).toBeTruthy()
  })

  it('flips months and says when a month has no dinners', async () => {
    renderWith(<CalendarView recipes={recipes} />)
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('planCalendar.nextMonth')
      })
    )
    expect(
      await screen.findByText(
        tk('planCalendar.emptyMonth', {
          month: formatMonth('2027-01')
        })
      )
    ).toBeTruthy()
    expect(backend.requests).toContain(
      'GET /api/v1/plans/days?from=2027-01-01&to=2027-01-31'
    )
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('planCalendar.today')
      })
    )
    expect(
      screen.getByRole('heading', {
        name: formatMonth('2026-12')
      })
    ).toBeTruthy()
  })

  it('dims past days and only lets days from today on be edited', async () => {
    await handAdd('2026-12-10', new Date(2026, 11, 8, 12))
    await handAdd('2026-12-14')
    renderWith(<CalendarView recipes={recipes} />)
    await screen.findByRole('button', {
      name: menuLabel('2026-12-14')
    })
    expect(
      screen.queryByRole('button', {
        name: menuLabel('2026-12-10')
      })
    ).toBeNull()
    expect(
      screen
        .getAllByRole('listitem')
        .filter((li) => li.className.includes('opacity-50')).length
    ).toBe(12)
  })

  it('opens the drawer to pick a dinner, and removes one from its menu', async () => {
    await handAdd('2026-12-14')
    renderWith(<CalendarView recipes={recipes} />)
    // An empty day offers to pick a recipe.
    const pick = (
      await screen.findAllByRole('button', {
        name: startsWithKey('planWeeks.pickRecipeOn')
      })
    )[0]
    fireEvent.click(pick)
    expect(screen.getByTestId('picker')).toBeTruthy()

    fireEvent.pointerDown(
      screen.getByRole('button', {
        name: menuLabel('2026-12-14')
      }),
      {
        button: 0,
        ctrlKey: false
      }
    )
    fireEvent.click(
      await screen.findByRole('menuitem', {
        name: tk('planWeeks.menu.removeDinner')
      })
    )
    // The calendar has no plan: the dinner is removed from the day itself,
    // and the month is read again without it.
    await waitFor(() =>
      expect(screen.queryByText(kottfars?.name ?? '')).toBeNull()
    )
    expect(backend.requests).toContain(
      'DELETE /api/v1/plans/days/2026-12-14/dinner'
    )
  })
})

describe('DaysWeeks without a plan (#136)', () => {
  beforeEach(async () => {
    vi.useFakeTimers({
      toFake: [
        'Date'
      ]
    })
    vi.setSystemTime(new Date(2026, 11, 13, 12))
    backend = await serveMockBackend()
  })
  afterEach(() => {
    cleanup()
    vi.useRealTimers()
  })

  it('shows the two weeks as day cards, and says when nothing is planned', async () => {
    renderWith(
      <DaysWeeks
        from="2026-12-13"
        to="2026-12-27"
        recipes={recipes}
        emptyText="empty"
      />
    )
    expect(await screen.findByText('empty')).toBeTruthy()
    // Every day from today on is a card you can add a dinner to.
    expect(
      screen.getAllByRole('button', {
        name: startsWithKey('planWeeks.pickRecipeOn')
      }).length
    ).toBe(15)
  })

  it('shows an error with a retry', async () => {
    let failed = false
    backend = await serveMockBackend({
      intercept: (request) => {
        if (failed || !request.url.includes('/plans/days?')) return undefined
        failed = true
        return Response.json(
          {
            status: 500
          },
          {
            status: 500
          }
        )
      }
    })
    renderWith(
      <DaysWeeks
        from="2026-12-13"
        to="2026-12-27"
        recipes={recipes}
        emptyText="empty"
      />
    )
    expect(await screen.findByRole('alert')).toBeTruthy()
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('common.retry')
      })
    )
    expect(await screen.findByText('empty')).toBeTruthy()
  })
})

describe('conditions outside a plan (#385)', () => {
  beforeEach(async () => {
    vi.useFakeTimers({
      toFake: [
        'Date'
      ]
    })
    vi.setSystemTime(new Date(2026, 11, 26, 12))
    backend = await serveMockBackend()
  })
  afterEach(() => {
    cleanup()
    vi.useRealTimers()
  })

  const addEvent = (input: PlanEventInput) =>
    backend.send('POST', '/api/v1/events', input)
  const eventsOn = async (date: string) =>
    (await backend.send(
      'GET',
      `/api/v1/events?from=${date}&to=${date}`
    )) as PlanEvent[]
  const leftovers = (date: string, source: string): PlanEventInput => ({
    date,
    kind: 'needLeftovers',
    source: {
      from: 'day',
      date: source
    },
    note: null
  })
  const openMenu = async (date: string) =>
    fireEvent.pointerDown(
      await screen.findByRole('button', {
        name: menuLabel(date)
      }),
      {
        button: 0,
        ctrlKey: false
      }
    )
  /** Opens the drawer for the day's only condition, through its menu. */
  async function editCondition(date: string) {
    await openMenu(date)
    fireEvent.click(
      await screen.findByRole('menuitem', {
        name: tk('planWeeks.menu.editConditions')
      })
    )
    fireEvent.click(
      await screen.findByRole('menuitem', {
        name: startsWithKey('planWeeks.condition.kindWithSummary')
      })
    )
    await screen.findByText(tk('planForms.eventDrawer.titleEdit'))
  }
  const weeks = (from = '2026-12-26', to = '2027-01-08') =>
    renderWith(
      <DaysWeeks
        from={from}
        to={to}
        recipes={recipes}
        emptyText="empty"
      />
    )

  it.each([
    [
      'the calendar',
      () => renderWith(<CalendarView recipes={recipes} />)
    ],
    [
      'the list without a plan',
      () => weeks()
    ]
  ])('removes a Rester with nothing to eat, in %s', async (_, show) => {
    await addEvent(leftovers('2026-12-28', '2026-12-27'))
    show()
    await screen.findByText(startsWithKey('planWeeks.day.noLeftoversFrom'))
    await editCondition('2026-12-28')
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('common.remove')
      })
    )
    await waitFor(() =>
      expect(
        screen.queryByText(startsWithKey('planWeeks.day.noLeftoversFrom'))
      ).toBeNull()
    )
    expect(await eventsOn('2026-12-28')).toEqual([])
    // The day takes a dinner again.
    expect(
      screen.getAllByRole('button', {
        name: startsWithKey('planWeeks.pickRecipeOn')
      }).length
    ).toBeGreaterThan(1)
  })

  it('adds a condition to an empty day', async () => {
    weeks()
    await openMenu('2026-12-30')
    fireEvent.click(
      await screen.findByRole('menuitem', {
        name: tk('planWeeks.menu.addCondition')
      })
    )
    fireEvent.click(
      await screen.findByRole('radio', {
        name: startsWithKey('plan.events.kindLabel.noDinner')
      })
    )
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('common.add')
      })
    )
    expect(await screen.findByText(tk('planWeeks.day.noDinner'))).toBeTruthy()
    expect(await eventsOn('2026-12-30')).toEqual([
      expect.objectContaining({
        kind: 'noDinner'
      })
    ])
  })

  it('changes a condition', async () => {
    await addEvent({
      date: '2026-12-30',
      kind: 'moreServings',
      servings: 6,
      note: null
    })
    weeks()
    await editCondition('2026-12-30')
    fireEvent.change(
      screen.getByRole('textbox', {
        name: startsWithKey('planForms.eventForm.servingsLabel')
      }),
      {
        target: {
          value: '8'
        }
      }
    )
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('common.save')
      })
    )
    await waitFor(async () =>
      expect(await eventsOn('2026-12-30')).toEqual([
        expect.objectContaining({
          servings: 8
        })
      ])
    )
  })

  it('takes leftovers from a day before the shown ones', async () => {
    await handAdd('2026-12-31', new Date(2026, 11, 26, 12))
    vi.setSystemTime(new Date(2026, 11, 26, 12))
    weeks('2027-01-01', '2027-01-31')
    await openMenu('2027-01-01')
    fireEvent.click(
      await screen.findByRole('menuitem', {
        name: tk('planWeeks.menu.addCondition')
      })
    )
    fireEvent.click(
      await screen.findByRole('radio', {
        name: startsWithKey('plan.events.kindLabel.needLeftovers')
      })
    )
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('common.add')
      })
    )
    await waitFor(async () =>
      expect(await eventsOn('2027-01-01')).toEqual([
        expect.objectContaining({
          source: {
            from: 'day',
            date: '2026-12-31'
          }
        })
      ])
    )
  })

  it('knows a Rester after the shown days, which keeps the last one cooking', async () => {
    await addEvent(leftovers('2027-01-01', '2026-12-31'))
    weeks('2026-12-26', '2026-12-31')
    await openMenu('2026-12-31')
    fireEvent.click(
      await screen.findByRole('menuitem', {
        name: tk('planWeeks.menu.addCondition')
      })
    )
    const noDinner = await screen.findByRole('radio', {
      name: startsWithKey('plan.events.kindLabel.noDinner')
    })
    expect((noDinner as HTMLInputElement).disabled).toBe(true)
  })

  it('leaves the conditions of days before today alone', async () => {
    vi.setSystemTime(new Date(2026, 11, 20, 12))
    await addEvent({
      date: '2026-12-22',
      kind: 'noDinner',
      note: null
    })
    vi.setSystemTime(new Date(2026, 11, 26, 12))
    renderWith(<CalendarView recipes={recipes} />)
    await screen.findByText(tk('planWeeks.day.noDinner'))
    expect(
      screen.queryByRole('button', {
        name: menuLabel('2026-12-22')
      })
    ).toBeNull()
  })
})
