// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, renderHook, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { expect, it, vi } from 'vitest'
import {
  registerShoppingMutations,
  useShoppingOp
} from '@/features/shopping/api'
import { type Plan, useSwapPlanDays } from './api'

const calls = vi.hoisted(() => [] as string[])

vi.mock('@/api/generated/client.gen', () => {
  const send = (method: string) => async (options: { url: string }) => {
    calls.push(`${method} ${options.url} sent`)
    // The shopping change is slow to answer; the swap is quick.
    await new Promise((resolve) =>
      setTimeout(resolve, options.url.includes('shopping') ? 50 : 0)
    )
    calls.push(`${method} ${options.url} answered`)
    return {
      data: {
        id: 'plan',
        status: 'draft',
        days: []
      }
    }
  }
  return {
    client: {
      get: send('GET'),
      put: send('PUT'),
      post: send('POST'),
      delete: send('DELETE')
    }
  }
})

it('sends a plan edit only after the shopping changes made before it (#81)', async () => {
  const queryClient = new QueryClient()
  registerShoppingMutations(queryClient)
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
  const { result } = renderHook(
    () => ({
      shopping: useShoppingOp(),
      swap: useSwapPlanDays()
    }),
    {
      wrapper
    }
  )
  act(() => {
    result.current.shopping.mutate({
      type: 'status',
      listId: 'list',
      itemId: 'item',
      status: 'inBasket'
    })
    result.current.swap.mutate({
      plan: {
        id: 'plan'
      } as Plan,
      from: '2026-12-13',
      to: '2026-12-26'
    })
  })
  await waitFor(() => expect(result.current.swap.isSuccess).toBe(true))
  const writes = calls.filter((call) => !call.startsWith('GET'))
  expect(writes.slice(0, 3)).toEqual([
    'PUT /api/v1/shopping-lists/{listId}/items/{itemId}/status sent',
    'PUT /api/v1/shopping-lists/{listId}/items/{itemId}/status answered',
    'POST /api/v1/plans/{planId}/swap sent'
  ])
})
