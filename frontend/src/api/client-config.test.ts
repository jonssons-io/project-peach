import { afterEach, describe, expect, it, vi } from 'vitest'
import { client } from '@/api/generated/client.gen'
import { getHealth, getStatus } from '@/api/generated/sdk.gen'
import { configureApiClient } from './client-config'

const getToken = vi.hoisted(() => vi.fn<() => Promise<string | null>>())

vi.mock('@clerk/react', () => ({
  getToken
}))

function mockFetch() {
  const fetchMock = vi.fn<typeof fetch>().mockImplementation(async () =>
    Response.json({
      value: 'ok',
      status: 'ok'
    })
  )
  configureApiClient()
  client.setConfig({
    baseUrl: 'https://api.test',
    fetch: fetchMock
  })
  return fetchMock
}

afterEach(() => {
  getToken.mockReset()
})

describe('configureApiClient', () => {
  it('sends the Clerk session token on API calls', async () => {
    getToken.mockResolvedValue('session-token')
    const fetchMock = mockFetch()

    await getStatus()

    const request = fetchMock.mock.calls[0][0] as Request
    expect(request.headers.get('Authorization')).toBe('Bearer session-token')
  })

  it('sends no Authorization header when signed out', async () => {
    getToken.mockResolvedValue(null)
    const fetchMock = mockFetch()

    await getStatus()

    const request = fetchMock.mock.calls[0][0] as Request
    expect(request.headers.has('Authorization')).toBe(false)
  })

  it('leaves public endpoints without a token', async () => {
    getToken.mockResolvedValue('session-token')
    const fetchMock = mockFetch()

    await getHealth()

    const request = fetchMock.mock.calls[0][0] as Request
    expect(request.headers.has('Authorization')).toBe(false)
    expect(getToken).not.toHaveBeenCalled()
  })
})
