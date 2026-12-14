// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { renderHook } from '@testing-library/react'
import type { ReactNode } from 'react'
import { expect, it, vi } from 'vitest'
import { freezerPacksQueryOptions } from '@/features/freezer/api'
import { freezerMealsQueryOptions } from '@/features/freezer/meals-api'
import {
  currentPlansQueryOptions,
  refreshAfterQueueDrain,
  useRefreshPlans
} from './api'

// The backend's pass changes the packs and the boxes without a request from
// us, so they are re-read on an interval and after the offline queue (#277).
it('reads the plan, the packs and the boxes again on an interval', () => {
  for (const options of [
    currentPlansQueryOptions(),
    freezerPacksQueryOptions(),
    freezerMealsQueryOptions()
  ]) {
    expect(options.refetchInterval).toBe(60_000)
  }
})

it('reads the plan, the packs and the boxes again after the queue is sent', async () => {
  const queryClient = new QueryClient()
  const order: string[] = []
  vi.spyOn(queryClient, 'resumePausedMutations').mockImplementation(
    async () => {
      order.push('queue')
      return []
    }
  )
  const invalidate = vi
    .spyOn(queryClient, 'invalidateQueries')
    .mockImplementation(async (filters) => {
      order.push(String(filters?.queryKey?.[0]))
    })
  await refreshAfterQueueDrain(queryClient)
  expect(order).toEqual([
    'queue',
    'plans',
    'freezer-packs',
    'freezer-meals'
  ])
  expect(invalidate).toHaveBeenCalledTimes(3)
})

it('reads the packs and the boxes again after every plan change', async () => {
  const queryClient = new QueryClient()
  const keys: string[] = []
  vi.spyOn(queryClient, 'invalidateQueries').mockImplementation(
    async (filters) => {
      keys.push(String(filters?.queryKey?.[0]))
    }
  )
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
  // Confirm, place, re-roll, swap, clear, extra and side all end in this.
  const { result } = renderHook(() => useRefreshPlans(), {
    wrapper
  })
  await result.current()
  expect(keys).toEqual(
    expect.arrayContaining([
      'plans',
      'freezer-packs',
      'freezer-meals'
    ])
  )
})
