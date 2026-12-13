// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { client } from '@/api/generated/client.gen'
import { tk } from '@/test/tk'
import { StatusPage } from './StatusPage'

function renderWithQuery() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false
      }
    }
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <StatusPage />
    </QueryClientProvider>
  )
}

function mockFetch(response: Response) {
  const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(response)
  client.setConfig({
    baseUrl: 'https://api.test',
    fetch: fetchMock
  })
  return fetchMock
}

afterEach(() => {
  cleanup()
})

describe('StatusPage', () => {
  it('shows the status value from the backend', async () => {
    const fetchMock = mockFetch(
      Response.json({
        value: 'Hello from Peach'
      })
    )

    renderWithQuery()

    expect(await screen.findByTestId('status-value')).toHaveProperty(
      'textContent',
      'Hello from Peach'
    )
    const request = fetchMock.mock.calls[0][0] as Request
    expect(request.url).toBe('https://api.test/api/v1/status')
  })

  it('shows an error when the backend fails', async () => {
    mockFetch(
      Response.json(
        {
          title: 'Internal Server Error',
          status: 500
        },
        {
          status: 500
        }
      )
    )

    renderWithQuery()

    expect(await screen.findByRole('alert')).toHaveProperty(
      'textContent',
      tk('status.unreachable')
    )
  })
})
