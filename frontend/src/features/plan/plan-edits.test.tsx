// @vitest-environment jsdom
// Plan edits (#326), through the fetch seam: which endpoint an edit goes to,
// what it reads again, the lane it is sent in, and an edit saved offline.
// What the server does with an edit is the contract scenarios' (src/api/contract).
import {
  dehydrate,
  hydrate,
  onlineManager,
  type QueryClient,
  QueryClientProvider,
  useQuery
} from '@tanstack/react-query'
import {
  act,
  cleanup,
  render,
  renderHook,
  screen,
  waitFor
} from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { DroppedChangesNotice } from '@/api/DroppedChangesNotice'
import {
  REC_CHILI,
  REC_COLESLAW,
  REC_JERK_PORK,
  REC_KOTTFARSSAS,
  REC_MOS
} from '@/api/mock-ids'
import {
  registerShoppingMutations,
  useShoppingOp
} from '@/features/shopping/api'
import { createQueryClient } from '@/integrations/tanstack-query/root-provider'
import { type MockBackend, serveMockBackend } from '@/test/mock-backend'
import { tk } from '@/test/tk'
import {
  type CurrentPlans,
  currentPlansQueryOptions,
  type Plan,
  type PlanWithUnusedBought
} from './api'
import { addDays, today } from './dates'
import { plannedDaysQueryOptions } from './days-api'
import { type PlanEdit, usePlanEdit } from './edits'
import type { PlanEvent } from './events-api'
import { eventsQueryOptions } from './events-api'

let backend: MockBackend

beforeEach(async () => {
  backend = await serveMockBackend()
})

afterEach(() => {
  cleanup()
  onlineManager.setOnline(true)
})

function setup<T>(hook: () => T, queryClient = createQueryClient()) {
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
  return {
    queryClient,
    ...renderHook(hook, {
      wrapper
    })
  }
}

const day = (n: number) => addDays(today(), n)

/** The requests sent since `since`, without reads. */
const writesSince = (since: number) =>
  backend.requests.slice(since).filter((r) => !r.startsWith('GET'))

const reads = (path: string) =>
  backend.requests.filter((r) => r.split('?')[0] === `GET ${path}`).length

async function startPlan(): Promise<Plan> {
  return (await backend.send('POST', '/api/v1/plans', {
    firstDay: day(1),
    lastDay: day(7),
    keepLaterDinners: true
  })) as Plan
}

describe('where an edit goes', () => {
  it('a pick and a clear on a plan go to its day; without a plan, to the day itself', async () => {
    const plan = await startPlan()
    const { result } = setup(() => usePlanEdit())
    const since = backend.requests.length
    await act(async () => {
      await result.current.run({
        kind: 'place',
        planId: plan.id,
        date: day(2),
        recipeId: REC_CHILI
      })
      await result.current.run({
        kind: 'clear',
        planId: plan.id,
        date: day(2)
      })
      await result.current.run({
        kind: 'place',
        date: day(20),
        recipeId: REC_CHILI
      })
      await result.current.run({
        kind: 'clear',
        date: day(20)
      })
    })
    expect(writesSince(since)).toEqual([
      `PUT /api/v1/plans/${plan.id}/days/${day(2)}/dinner`,
      `DELETE /api/v1/plans/${plan.id}/days/${day(2)}/dinner`,
      `PUT /api/v1/plans/days/${day(20)}/dinner`,
      `DELETE /api/v1/plans/days/${day(20)}/dinner`
    ])
    expect(result.current.state).toEqual({
      status: 'idle'
    })
  })

  it('saving an event adds it, or changes it when it has an id', async () => {
    const { result } = setup(() => usePlanEdit())
    const since = backend.requests.length
    await act(() =>
      result.current.run({
        kind: 'saveEvent',
        input: {
          date: day(3),
          kind: 'limitedTime',
          maxMinutes: 30,
          note: null
        }
      })
    )
    const [event] = (await backend.send(
      'GET',
      `/api/v1/events?from=${day(3)}&to=${day(3)}`
    )) as PlanEvent[]
    await act(() =>
      result.current.run({
        kind: 'saveEvent',
        eventId: event.id,
        input: {
          date: day(3),
          kind: 'limitedTime',
          maxMinutes: 20,
          note: null
        }
      })
    )
    await act(() =>
      result.current.run({
        kind: 'deleteEvent',
        eventId: event.id
      })
    )
    expect(writesSince(since)).toEqual([
      'POST /api/v1/events',
      `PUT /api/v1/events/${event.id}`,
      `DELETE /api/v1/events/${event.id}`
    ])
  })

  it('taking ready-made boxes adds a need-leftovers event from the freezer', async () => {
    const groups = (await backend.send('GET', '/api/v1/freezer-meals')) as {
      meals: {
        id: string
        plannedFor: string | null
      }[]
    }[]
    const box = groups
      .flatMap((group) => group.meals)
      .find((meal) => meal.plannedFor === null)
    if (!box) throw new Error('The demo freezer has a free box')
    const { result } = setup(() => usePlanEdit())
    await act(() =>
      result.current.run({
        kind: 'takeFromFreezer',
        date: day(4),
        mealIds: [
          box.id
        ]
      })
    )
    expect(
      await backend.send('GET', `/api/v1/events?from=${day(4)}&to=${day(4)}`)
    ).toEqual([
      expect.objectContaining({
        kind: 'needLeftovers',
        source: {
          from: 'freezer',
          mealIds: [
            box.id
          ]
        }
      })
    ])
  })

  it('a refused edit is failed with its problem code, until the next edit', async () => {
    const { result } = setup(() => usePlanEdit())
    let saved = true
    await act(async () => {
      saved = await result.current.run({
        kind: 'place',
        date: day(-1),
        recipeId: REC_CHILI
      })
    })
    expect(saved).toBe(false)
    // The hook shows it on its next render, which TanStack Query schedules.
    await waitFor(() =>
      expect(result.current.state).toMatchObject({
        status: 'failed',
        edit: {
          kind: 'place',
          date: day(-1)
        }
      })
    )
    await act(() =>
      result.current.run({
        kind: 'place',
        date: day(1),
        recipeId: REC_CHILI
      })
    )
    await waitFor(() =>
      expect(result.current.state).toEqual({
        status: 'idle'
      })
    )
  })
})

describe('what an edit reads again', () => {
  // Events re-propose the days they touch; they didn't re-read them before #326.
  it('an event re-reads the planned days and the plans on screen', async () => {
    const { result } = setup(() => ({
      days: useQuery(plannedDaysQueryOptions(day(2), day(2))),
      plans: useQuery(currentPlansQueryOptions()),
      edit: usePlanEdit()
    }))
    await waitFor(() => expect(result.current.days.isSuccess).toBe(true))
    await waitFor(() => expect(result.current.plans.isSuccess).toBe(true))
    const days = reads('/api/v1/plans/days')
    const plans = reads('/api/v1/plans/current')
    await act(() =>
      result.current.edit.run({
        kind: 'saveEvent',
        input: {
          date: day(2),
          kind: 'noDinner',
          note: null
        }
      })
    )
    expect(reads('/api/v1/plans/days')).toBe(days + 1)
    expect(reads('/api/v1/plans/current')).toBe(plans + 1)
  })

  it('a dinner on a day re-reads the events and the planned days, and settles after', async () => {
    const { result, queryClient } = setup(() => ({
      days: useQuery(plannedDaysQueryOptions(day(5), day(5))),
      events: useQuery(eventsQueryOptions(day(5), day(5))),
      edit: usePlanEdit()
    }))
    await waitFor(() => expect(result.current.days.isSuccess).toBe(true))
    await waitFor(() => expect(result.current.events.isSuccess).toBe(true))
    await act(() =>
      result.current.edit.run({
        kind: 'place',
        date: day(5),
        recipeId: REC_KOTTFARSSAS
      })
    )
    // `run` settled after the days were read again, so they have the dinner.
    expect(
      queryClient.getQueryData(plannedDaysQueryOptions(day(5), day(5)).queryKey)
    ).toEqual([
      expect.objectContaining({
        dinner: expect.objectContaining({
          recipeId: REC_KOTTFARSSAS
        })
      })
    ])
    expect(reads('/api/v1/events')).toBe(2)
  })

  it('an edit of a plan day shows the answered plan at once, without the warning field', async () => {
    const plan = await startPlan()
    const queryClient = createQueryClient()
    queryClient.setQueryData<CurrentPlans>(
      currentPlansQueryOptions().queryKey,
      {
        active: null,
        draft: plan
      }
    )
    const { result } = setup(() => usePlanEdit(), queryClient)
    await act(() =>
      result.current.run({
        kind: 'place',
        planId: plan.id,
        date: day(3),
        recipeId: REC_KOTTFARSSAS
      })
    )
    // Nothing on screen reads the plans, so the cache holds the answer.
    const cached = queryClient.getQueryData<CurrentPlans>(
      currentPlansQueryOptions().queryKey
    )?.draft as PlanWithUnusedBought
    expect(cached).not.toHaveProperty('unusedBought')
    expect(cached.days.find((d) => d.date === day(3))?.dinner?.recipeId).toBe(
      REC_KOTTFARSSAS
    )
  })
})

describe('the lane', () => {
  it('sends a plan edit only after the shopping changes made before it (#81)', async () => {
    const sent: string[] = []
    backend = await serveMockBackend({
      // The shopping change is slow to answer; nothing else is.
      intercept: async (request) => {
        const path = new URL(request.url).pathname
        if (request.method === 'GET') return undefined
        sent.push(`${request.method} ${path} sent`)
        if (path.includes('shopping')) {
          await new Promise((resolve) => setTimeout(resolve, 50))
          sent.push(`${request.method} ${path} answered`)
          return new Response(null, {
            status: 204
          })
        }
        return undefined
      }
    })
    const queryClient = createQueryClient()
    registerShoppingMutations(queryClient)
    const { result } = setup(
      () => ({
        shopping: useShoppingOp(),
        edit: usePlanEdit()
      }),
      queryClient
    )
    let edited: Promise<boolean> = Promise.resolve(false)
    act(() => {
      result.current.shopping.mutate({
        type: 'status',
        listId: 'list',
        itemId: 'item',
        status: 'inBasket'
      })
      edited = result.current.edit.run({
        kind: 'place',
        date: day(1),
        recipeId: REC_CHILI
      })
    })
    await act(() => edited)
    expect(sent.slice(0, 3)).toEqual([
      'PUT /api/v1/shopping-lists/list/items/item/status sent',
      'PUT /api/v1/shopping-lists/list/items/item/status answered',
      `PUT /api/v1/plans/days/${day(1)}/dinner sent`
    ])
  })
})

describe('an edit made offline', () => {
  /** What the offline cache saves and restores, mutations included. */
  const reload = (from: QueryClient) => {
    const restored = createQueryClient()
    hydrate(restored, JSON.parse(JSON.stringify(dehydrate(from))))
    return restored
  }

  it('waits, and is sent after a reload once there is a signal', async () => {
    onlineManager.setOnline(false)
    const { result, queryClient, unmount } = setup(() => usePlanEdit())
    act(() => {
      void result.current.run({
        kind: 'place',
        date: day(6),
        recipeId: REC_KOTTFARSSAS
      })
    })
    await waitFor(() =>
      expect(result.current.state).toMatchObject({
        status: 'pending'
      })
    )
    unmount()
    const restored = reload(queryClient)
    expect(backend.requests).not.toContain(
      `PUT /api/v1/plans/days/${day(6)}/dinner`
    )

    onlineManager.setOnline(true)
    await restored.resumePausedMutations()
    expect(backend.requests).toContain(
      `PUT /api/v1/plans/days/${day(6)}/dinner`
    )
    const [saved] = (await backend.send(
      'GET',
      `/api/v1/plans/days?from=${day(6)}&to=${day(6)}`
    )) as Plan['days']
    expect(saved.dinner?.recipeId).toBe(REC_KOTTFARSSAS)
  })

  it('switches a leftovers day’s side to Laga ny once there is a signal (#341)', async () => {
    const { id } = await startPlan()
    const path = `/api/v1/plans/${id}/days`
    await backend.send('PUT', `${path}/${day(1)}/dinner`, {
      recipeId: REC_JERK_PORK
    })
    await backend.send('POST', '/api/v1/events', {
      date: day(2),
      kind: 'needLeftovers',
      source: {
        from: 'day',
        date: day(1)
      },
      note: null
    })
    const eaten = async () => {
      const { draft } = (await backend.send(
        'GET',
        '/api/v1/plans/current'
      )) as CurrentPlans
      return draft?.days[1].dinner?.sides.map((side) => side.leftovers)
    }
    expect(await eaten()).toEqual([
      true,
      false
    ])

    onlineManager.setOnline(false)
    const { result, queryClient, unmount } = setup(() => usePlanEdit())
    act(() => {
      void result.current.run({
        kind: 'side',
        planId: id,
        date: day(2),
        sides: [
          {
            kind: 'recipe',
            recipeId: REC_COLESLAW,
            leftovers: false
          },
          {
            kind: 'recipe',
            recipeId: REC_MOS
          }
        ]
      })
    })
    await waitFor(() =>
      expect(result.current.state).toMatchObject({
        status: 'pending'
      })
    )
    unmount()
    const restored = reload(queryClient)
    onlineManager.setOnline(true)
    await restored.resumePausedMutations()

    expect(await eaten()).toEqual([
      false,
      false
    ])
  })
})

describe('an edit nobody watches any more', () => {
  const reload = (from: QueryClient) => {
    const restored = createQueryClient()
    hydrate(restored, JSON.parse(JSON.stringify(dehydrate(from))))
    return restored
  }

  /** Makes an edit offline, then closes what made it. */
  async function leaveOffline(edit: PlanEdit) {
    onlineManager.setOnline(false)
    const { result, queryClient, unmount } = setup(() => usePlanEdit())
    act(() => {
      void result.current.run(edit)
    })
    await waitFor(() =>
      expect(result.current.state).toMatchObject({
        status: 'pending'
      })
    )
    unmount()
    return queryClient
  }

  const showNotice = (queryClient: QueryClient) =>
    render(<DroppedChangesNotice />, {
      wrapper: ({ children }: { children: ReactNode }) => (
        <QueryClientProvider client={queryClient}>
          {children}
        </QueryClientProvider>
      )
    })

  const pastDinner: PlanEdit = {
    kind: 'place',
    date: day(-1),
    recipeId: REC_CHILI
  }

  it('says so in the notice when the server refuses it after a reload', async () => {
    const restored = reload(await leaveOffline(pastDinner))
    showNotice(restored)

    onlineManager.setOnline(true)
    await act(() => restored.resumePausedMutations())

    expect((await screen.findByRole('status')).textContent).toContain(
      tk('planPage.editDropped')
    )
  })

  it('says so when the drawer that made it was closed before it was sent', async () => {
    const queryClient = await leaveOffline(pastDinner)
    showNotice(queryClient)

    onlineManager.setOnline(true)
    await act(() => queryClient.resumePausedMutations())

    expect((await screen.findByRole('status')).textContent).toContain(
      tk('planPage.editDropped')
    )
  })

  it('says the changes were not saved when the server fails', async () => {
    backend = await serveMockBackend({
      intercept: (request) =>
        request.method === 'PUT'
          ? Response.json(
              {
                status: 500,
                title: 'Internal Server Error'
              },
              {
                status: 500
              }
            )
          : undefined
    })
    const queryClient = await leaveOffline({
      ...pastDinner,
      date: day(2)
    })
    showNotice(queryClient)

    onlineManager.setOnline(true)
    await act(() => queryClient.resumePausedMutations())

    expect((await screen.findByRole('status')).textContent).toContain(
      tk('common.changesNotSaved')
    )
  })

  it('leaves a refused edit to what made it while that is still open', async () => {
    const queryClient = createQueryClient()
    showNotice(queryClient)
    const { result } = setup(() => usePlanEdit(), queryClient)

    await act(() => result.current.run(pastDinner))

    await waitFor(() =>
      expect(result.current.state).toMatchObject({
        status: 'failed'
      })
    )
    expect(screen.queryByRole('status')).toBeNull()
  })
})
