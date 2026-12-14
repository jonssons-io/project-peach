// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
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
import { tk } from '@/test/tk'
import type { PlanDay } from './api'
import { CalendarView } from './CalendarView'
import { DaysWeeks } from './DaysWeeks'
import { formatMonth, formatWeekdayAndDay } from './dates'

const listDays = vi.fn<(from: string, to: string) => Promise<PlanDay[]>>()
const removeDinner = vi.fn()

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

vi.mock('./days-api', () => ({
  plannedDaysQueryOptions: (from: string, to: string) => ({
    queryKey: [
      'plans',
      'days',
      from,
      to
    ],
    queryFn: () => listDays(from, to),
    retry: false
  }),
  useRemoveDayDinner: () => ({
    mutate: removeDinner,
    reset: vi.fn(),
    isPending: false,
    isError: false
  })
}))

vi.mock('@/features/ingredients/api', () => ({
  ingredientsQueryOptions: () => ({
    queryKey: [
      'ingredients'
    ],
    queryFn: async () => []
  }),
  proteinFamiliesQueryOptions: () => ({
    queryKey: [
      'protein-families'
    ],
    queryFn: async () => []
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

const day = (date: string): PlanDay => ({
  date,
  dinner: {
    recipeId: REC_KOTTFARSSAS,
    recipeName: kottfars?.name ?? '',
    servings: 4,
    side: null,
    leftoversOf: null,
    fromFreezer: [],
    packs: [],
    extra: null
  },
  noSuitableOption: null,
  brokenRules: []
})

const menuLabel = (date: string) =>
  tk('planWeeks.menu.label', {
    day: formatWeekdayAndDay(date)
  })
/** Matches a text that starts with the key, whatever its values. */
const startsWithKey = (key: string) =>
  new RegExp(`^${key.replaceAll('.', '\\.')}`)

function renderWith(ui: ReactNode) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false
      }
    }
  })
  return render(
    <QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>
  )
}

describe('CalendarView (#136)', () => {
  beforeEach(() => {
    vi.useFakeTimers({
      toFake: [
        'Date'
      ]
    })
    // A Sunday in the middle of the month.
    vi.setSystemTime(new Date(2026, 11, 13, 12))
    listDays.mockReset()
    listDays.mockResolvedValue([])
    removeDinner.mockReset()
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
      expect(listDays).toHaveBeenCalledWith('2026-12-01', '2026-12-31')
    )
  })

  it('shows a planned day with the plan view’s day card', async () => {
    listDays.mockResolvedValue([
      day('2026-12-20')
    ])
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
    await waitFor(() =>
      expect(listDays).toHaveBeenLastCalledWith('2027-01-01', '2027-01-31')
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
    listDays.mockResolvedValue([
      day('2026-12-10'),
      day('2026-12-14')
    ])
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
    listDays.mockResolvedValue([
      day('2026-12-14')
    ])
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
    expect(removeDinner).toHaveBeenCalledWith({
      date: '2026-12-14'
    })
  })
})

describe('DaysWeeks without a plan (#136)', () => {
  beforeEach(() => {
    vi.useFakeTimers({
      toFake: [
        'Date'
      ]
    })
    vi.setSystemTime(new Date(2026, 11, 13, 12))
    listDays.mockReset()
    listDays.mockResolvedValue([])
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
    listDays.mockRejectedValueOnce(new Error('boom'))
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
