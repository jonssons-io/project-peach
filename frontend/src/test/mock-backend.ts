// The fetch seam for tests (#326): the generated client talks to the mock
// adapter (`createMockApi`), a household of its own per call, as the app does
// with VITE_MOCK_API=true. Tests cross a module's interface and see what it
// sent, instead of mocking the api modules behind it.
import { client } from '@/api/generated/client.gen'
import { createMockApi, type MockApiOptions } from '@/api/mocks'

export type MockBackend = {
  /** Every request the client sent, as "METHOD /path?query", oldest first. */
  requests: string[]
  /** Sets the household up through the API, past the client: not recorded. */
  send: (method: string, path: string, body?: unknown) => Promise<unknown>
}

/**
 * Points the generated client at a new mock household. `intercept` answers a
 * request before the mock does, e.g. to make one fail; undefined passes it on.
 */
export async function serveMockBackend(
  options: MockApiOptions & {
    intercept?: (
      request: Request
    ) => Response | undefined | Promise<Response | undefined>
  } = {}
): Promise<MockBackend> {
  const { intercept, ...mockOptions } = options
  const api = await createMockApi({
    companion: false,
    ...mockOptions
  })
  const requests: string[] = []
  client.setConfig({
    baseUrl: 'http://mock',
    fetch: async (input: RequestInfo | URL) => {
      const request = input as Request
      const url = new URL(request.url)
      requests.push(`${request.method} ${url.pathname}${url.search}`)
      return (
        (await intercept?.(request)) ??
        (await api(request)) ??
        new Response('Not in the mock', {
          status: 501
        })
      )
    }
  })
  return {
    requests,
    send: async (method, path, body) => {
      const response = await api(
        new Request(`http://mock${path}`, {
          method,
          body: body === undefined ? undefined : JSON.stringify(body),
          headers: {
            'Content-Type': 'application/json'
          }
        })
      )
      if (!response) throw new Error(`Not in the mock: ${method} ${path}`)
      const text = await response.text()
      if (!response.ok) throw new Error(`${response.status}: ${text}`)
      return text ? JSON.parse(text) : undefined
    }
  }
}
