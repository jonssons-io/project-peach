// @vitest-environment jsdom
// Each change of the active plan's dinners shows the warning it answered
// with, re-reads the shopping lists and goes through the shopping queue
// (#80, #301).
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, renderHook, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { UnusedBought } from '@/api/generated/types.gen'
import {
  SHOPPING_QUEUE,
  shoppingListsQueryOptions
} from '@/features/shopping/api'
import {
  type CurrentPlans,
  currentPlansQueryOptions,
  type Plan,
  useSwapPlanDays
} from './api'
import { useClearPlannedDinners } from './clear-api'
import { usePlaceDayDinner, useRemoveDayDinner } from './days-api'
import { useDeleteEvent } from './events-api'
import { dismissUnusedBought, useUnusedBought } from './unused-bought'

const warning: UnusedBought = {
  droppedDinners: [
    {
      date: '2026-12-21',
      recipeId: 'r1'
    }
  ],
  items: [
    {
      ingredientId: 'chicken',
      name: 'Kycklingfilé',
      amount: 500,
      unit: 'g'
    }
  ],
  movedDinners: [],
  mayGoStale: []
}

const answer = vi.hoisted(() => ({
  body: {} as Record<string, unknown>
}))

vi.mock('@/api/generated/client.gen', () => {
  const send = async () => ({
    data: answer.body
  })
  return {
    client: {
      get: send,
      put: send,
      post: send,
      delete: send
    }
  }
})

afterEach(() => dismissUnusedBought())

function setup<T>(hook: () => T) {
  const queryClient = new QueryClient()
  const invalidate = vi.spyOn(queryClient, 'invalidateQueries')
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
  const rendered = renderHook(
    () => ({
      mutation: hook(),
      warning: useUnusedBought()
    }),
    {
      wrapper
    }
  )
  const listsReread = () =>
    invalidate.mock.calls.some(
      ([filters]) =>
        JSON.stringify(filters?.queryKey) ===
        JSON.stringify(shoppingListsQueryOptions().queryKey)
    )
  return {
    ...rendered,
    queryClient,
    listsReread
  }
}

describe('changes that answer with unusedBought', () => {
  it('a hand-added day: placing a dinner shows the warning and re-reads the lists', async () => {
    answer.body = {
      date: '2026-12-21',
      dinner: null,
      unusedBought: warning
    }
    const { result, listsReread } = setup(() => usePlaceDayDinner())
    act(() =>
      result.current.mutation.mutate({
        date: '2026-12-21',
        recipeId: 'r2'
      })
    )
    await waitFor(() => expect(result.current.mutation.isSuccess).toBe(true))
    expect(result.current.warning).toEqual(warning)
    expect(listsReread()).toBe(true)
  })

  it('a hand-added day: removing a dinner with null hides an earlier warning', async () => {
    answer.body = {
      unusedBought: warning
    }
    const { result } = setup(() => ({
      place: usePlaceDayDinner(),
      remove: useRemoveDayDinner()
    }))
    act(() =>
      result.current.mutation.place.mutate({
        date: '2026-12-21',
        recipeId: 'r2'
      })
    )
    await waitFor(() => expect(result.current.warning).toEqual(warning))
    answer.body = {
      unusedBought: null
    }
    act(() =>
      result.current.mutation.remove.mutate({
        date: '2026-12-21'
      })
    )
    await waitFor(() =>
      expect(result.current.mutation.remove.isSuccess).toBe(true)
    )
    expect(result.current.warning).toBeNull()
  })

  it('clearing all shows the warning and re-reads the lists', async () => {
    answer.body = {
      active: null,
      draft: null,
      unusedBought: warning
    }
    const { result, listsReread } = setup(() => useClearPlannedDinners())
    act(() => result.current.mutation.mutate())
    await waitFor(() => expect(result.current.mutation.isSuccess).toBe(true))
    expect(result.current.warning).toEqual(warning)
    expect(listsReread()).toBe(true)
  })

  it('removing an event reads the warning from the 200 body', async () => {
    answer.body = {
      unusedBought: warning
    }
    const { result, listsReread } = setup(() => useDeleteEvent())
    act(() =>
      result.current.mutation.mutate({
        id: 'e1',
        date: '2026-12-21',
        kind: 'noDinner',
        note: null
      })
    )
    await waitFor(() => expect(result.current.mutation.isSuccess).toBe(true))
    expect(result.current.warning).toEqual(warning)
    expect(listsReread()).toBe(true)
  })

  it('an edit of the active plan shows the warning and keeps it out of the cached plan', async () => {
    answer.body = {
      id: 'plan',
      status: 'active',
      days: [],
      unusedBought: warning
    }
    const { result, queryClient } = setup(() => useSwapPlanDays())
    queryClient.setQueryData<CurrentPlans>(
      currentPlansQueryOptions().queryKey,
      {
        active: null,
        draft: null
      }
    )
    act(() =>
      result.current.mutation.mutate({
        plan: {
          id: 'plan'
        } as Plan,
        from: '2026-12-21',
        to: '2026-12-22'
      })
    )
    await waitFor(() => expect(result.current.mutation.isSuccess).toBe(true))
    expect(result.current.warning).toEqual(warning)
    const cached = queryClient.getQueryData<CurrentPlans>(
      currentPlansQueryOptions().queryKey
    )
    expect(cached?.active).toEqual({
      id: 'plan',
      status: 'active',
      days: []
    })
  })

  it('an edit of a draft leaves the warning alone', async () => {
    answer.body = {
      unusedBought: warning
    }
    const { result } = setup(() => ({
      place: usePlaceDayDinner(),
      swap: useSwapPlanDays()
    }))
    act(() =>
      result.current.mutation.place.mutate({
        date: '2026-12-21',
        recipeId: 'r2'
      })
    )
    await waitFor(() => expect(result.current.warning).toEqual(warning))
    answer.body = {
      id: 'draft',
      status: 'draft',
      days: [],
      unusedBought: null
    }
    act(() =>
      result.current.mutation.swap.mutate({
        plan: {
          id: 'draft'
        } as Plan,
        from: '2026-12-21',
        to: '2026-12-22'
      })
    )
    await waitFor(() =>
      expect(result.current.mutation.swap.isSuccess).toBe(true)
    )
    expect(result.current.warning).toEqual(warning)
  })

  it('every one of them goes through the shopping queue', async () => {
    answer.body = {
      unusedBought: null
    }
    const { result, queryClient } = setup(() => ({
      place: usePlaceDayDinner(),
      remove: useRemoveDayDinner(),
      clear: useClearPlannedDinners(),
      deleteEvent: useDeleteEvent()
    }))
    act(() => {
      result.current.mutation.place.mutate({
        date: '2026-12-21',
        recipeId: 'r2'
      })
      result.current.mutation.remove.mutate({
        date: '2026-12-21'
      })
      result.current.mutation.clear.mutate()
      result.current.mutation.deleteEvent.mutate({
        id: 'e1',
        date: '2026-12-21',
        kind: 'noDinner',
        note: null
      })
    })
    const mutations = queryClient.getMutationCache().getAll()
    expect(mutations).toHaveLength(4)
    for (const mutation of mutations) {
      expect(mutation.options.scope).toEqual(SHOPPING_QUEUE)
    }
    await waitFor(() =>
      expect(result.current.mutation.deleteEvent.isSuccess).toBe(true)
    )
  })
})
