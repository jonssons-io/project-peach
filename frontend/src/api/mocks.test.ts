// The in-memory backend as a whole (#310): what it does around the feature
// mocks, which their own tests don't see.
import { describe, expect, it, vi } from 'vitest'
import { REC_CHILI } from '@/api/mock-ids'
import { addDays, today } from '@/features/plan/dates'
import { createMockApi } from './mocks'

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

  // What a change answers, unusedBought included, is the contract
  // scenarios' (src/api/contract). Pushing to open phones is the mock's own.
  it('a change of a dinner pushes to open phones, and its answer gets unusedBought', async () => {
    const { send, pushed } = await setup()
    const placed = await send(
      'PUT',
      `/api/v1/plans/days/${addDays(today(), 1)}/dinner`,
      {
        recipeId: REC_CHILI
      }
    )
    expect(placed.status).toBe(200)
    expect(placed.body).toHaveProperty('unusedBought', null)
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
