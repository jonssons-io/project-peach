// @vitest-environment jsdom
// A plan edit's answer carries the warning about bought goods it left unused
// (#80, #301), and the app's QueryClient shows it and re-reads the shopping
// lists, whichever edit it was (#310). Through the fetch seam, with the
// answers set here: which edits answer with what is the contract's, checked
// by the contract scenarios (change-after-shopping.scenario.ts).
import { QueryClientProvider, useQuery } from '@tanstack/react-query'
import { act, renderHook, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, expect, it } from 'vitest'
import { client } from '@/api/generated/client.gen'
import type { UnusedBought } from '@/api/generated/types.gen'
import { shoppingListsQueryOptions } from '@/features/shopping/api'
import { createQueryClient } from '@/integrations/tanstack-query/root-provider'
import { type PlanEdit, usePlanEdit } from './edits'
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

/** What the next change is answered with. Reads answer an empty list. */
let answer: unknown
let listReads = 0

beforeEach(() => {
  listReads = 0
  client.setConfig({
    baseUrl: 'http://backend.test',
    fetch: async (input: RequestInfo | URL) => {
      const request = input as Request
      if (request.method === 'GET') {
        if (new URL(request.url).pathname === '/api/v1/shopping-lists') {
          listReads += 1
        }
        return Response.json([])
      }
      return Response.json(answer)
    }
  })
})

afterEach(() => dismissUnusedBought())

function setup() {
  const queryClient = createQueryClient()
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
  const { result } = renderHook(
    () => ({
      edit: usePlanEdit(),
      warning: useUnusedBought(),
      lists: useQuery(shoppingListsQueryOptions())
    }),
    {
      wrapper
    }
  )
  const run = async (edit: PlanEdit, body: unknown) => {
    answer = body
    await act(() => result.current.edit.run(edit))
  }
  return {
    result,
    run
  }
}

const place: PlanEdit = {
  kind: 'place',
  date: '2026-12-21',
  recipeId: 'r2'
}

it('shows the warning an edit answered with, and re-reads the lists', async () => {
  const { result, run } = setup()
  await waitFor(() => expect(result.current.lists.isSuccess).toBe(true))
  const before = listReads
  await run(place, {
    date: '2026-12-21',
    dinner: null,
    unusedBought: warning
  })
  expect(result.current.warning).toEqual(warning)
  expect(listReads).toBeGreaterThan(before)
})

it('a later edit of the active plan that answers null hides it', async () => {
  const { result, run } = setup()
  await run(place, {
    unusedBought: warning
  })
  await run(
    {
      kind: 'clear',
      date: '2026-12-21'
    },
    {
      unusedBought: null
    }
  )
  expect(result.current.warning).toBeNull()
})

it('an edit of a draft leaves the warning alone', async () => {
  const { result, run } = setup()
  await run(place, {
    unusedBought: warning
  })
  await run(
    {
      kind: 'swap',
      planId: 'draft',
      from: '2026-12-21',
      to: '2026-12-22'
    },
    {
      id: 'draft',
      status: 'draft',
      days: [],
      unusedBought: null
    }
  )
  expect(result.current.warning).toEqual(warning)
})

it('an answer without the field leaves the warning alone', async () => {
  const { result, run } = setup()
  await run(place, {
    unusedBought: warning
  })
  // Starting a draft answers with the draft alone.
  await run(
    {
      kind: 'start',
      period: {
        firstDay: '2026-12-21',
        lastDay: '2026-12-27',
        keepLaterDinners: true
      }
    },
    {
      id: 'draft',
      status: 'draft',
      days: []
    }
  )
  expect(result.current.warning).toEqual(warning)
})
