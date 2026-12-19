// The in-memory backend as a whole (#310): what it does around the feature
// mocks, which their own tests don't see.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { REC_CHILI } from '@/api/mock-ids'
import { addDays, today } from '@/features/plan/dates'
import { createMockApi } from './mocks'

beforeEach(() => {
  // The pretend shopper who joins a list a few seconds later stays away.
  vi.useFakeTimers({
    toFake: [
      'setTimeout',
      'clearTimeout'
    ]
  })
})

afterEach(() => {
  vi.useRealTimers()
})

async function setup() {
  const pushed = vi.fn()
  const api = await createMockApi({
    onShoppingChanged: pushed
  })
  const send = async (method: string, path: string, body?: unknown) => {
    const response = await api(
      new Request(`http://mock${path}`, {
        method,
        body: body === undefined ? undefined : JSON.stringify(body),
        headers: {
          'Content-Type': 'application/json'
        }
      })
    )
    if (!response) throw new Error(`Not mocked: ${method} ${path}`)
    const text = await response.text()
    return {
      status: response.status,
      body: text ? JSON.parse(text) : null
    }
  }
  return {
    api,
    send,
    pushed
  }
}

describe('createMockApi', () => {
  it('answers undefined for a request it does not know, so it can be passed on', async () => {
    const { api } = await setup()
    expect(
      await api(new Request('http://mock/api/v1/not-in-the-contract'))
    ).toBeUndefined()
  })

  it('a change to a dinner of the plan that was shopped for answers what it left over, and pushes', async () => {
    const { send, pushed } = await setup()
    const first = today()
    const draft = await send('POST', '/api/v1/plans', {
      firstDay: first,
      lastDay: addDays(first, 6),
      keepLaterDinners: true
    })
    expect(draft.status).toBe(201)
    // Today's dinner is picked, not left to the proposal. A draft edit has
    // the field, and leaves the active plan's lists alone.
    const draftEdit = await send(
      'PUT',
      `/api/v1/plans/${draft.body.id}/days/${first}/dinner`,
      {
        recipeId: REC_CHILI
      }
    )
    expect(draftEdit.status).toBe(200)
    expect(draftEdit.body.unusedBought).toBeNull()

    const confirmed = await send(
      'POST',
      `/api/v1/plans/${draft.body.id}/confirm`
    )
    expect(confirmed.status).toBe(200)
    // Nothing was bought yet.
    expect(confirmed.body.unusedBought).toBeNull()

    const [big] = (await send('GET', '/api/v1/shopping-lists')).body
    for (const item of big.items) {
      await send(
        'PUT',
        `/api/v1/shopping-lists/${big.id}/items/${item.id}/status`,
        {
          status: 'inBasket'
        }
      )
    }
    const finished = await send(
      'POST',
      `/api/v1/shopping-lists/${big.id}/finish`,
      {}
    )
    expect(finished.status).toBe(200)

    pushed.mockClear()
    const removed = await send(
      'DELETE',
      `/api/v1/plans/${draft.body.id}/days/${first}/dinner`
    )
    expect(removed.status).toBe(200)
    expect(removed.body.unusedBought.droppedDinners).toEqual([
      {
        date: first,
        recipeId: REC_CHILI
      }
    ])
    expect(removed.body.unusedBought.items.length).toBeGreaterThan(0)
    expect(pushed).toHaveBeenCalledTimes(1)
  })

  it('a change without the field is answered as the feature mock answered it, and a read does not push', async () => {
    const { send, pushed } = await setup()
    const created = await send('POST', '/api/v1/store-categories', {
      name: 'Ny kategori'
    })
    expect(created.status).toBe(201)
    expect(created.body).not.toHaveProperty('unusedBought')
    await send('GET', '/api/v1/plans/current')
    expect(pushed).not.toHaveBeenCalled()
  })
})
