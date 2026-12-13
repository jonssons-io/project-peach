// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import type { ComponentProps } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { client } from '@/api/generated/client.gen'
import { tk } from '@/test/tk'
import { PushPanel } from './PushPanel'

function renderPanel(props: ComponentProps<typeof PushPanel>) {
  const queryClient = new QueryClient({
    defaultOptions: {
      mutations: {
        retry: false
      }
    }
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <PushPanel {...props} />
    </QueryClientProvider>
  )
}

afterEach(() => {
  cleanup()
})

describe('PushPanel', () => {
  it('says when the VAPID key is missing', () => {
    renderPanel({
      vapidPublicKey: '',
      support: 'supported'
    })
    expect(screen.getByRole('alert').textContent).toBe(tk('push.notConfigured'))
  })

  it('tells iPhone users to add the app to the Home Screen', () => {
    renderPanel({
      vapidPublicKey: 'key',
      support: 'needs-install'
    })
    expect(screen.getByText(tk('push.needsInstall'))).toBeTruthy()
    expect(
      screen.queryByRole('button', {
        name: tk('push.turnOn')
      })
    ).toBeNull()
  })

  it('sends a test push and shows how many devices got it', async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      Response.json(
        {
          sent: 2,
          removed: 0,
          failed: 0
        },
        {
          status: 200
        }
      )
    )
    client.setConfig({
      baseUrl: 'https://api.test',
      fetch: fetchMock
    })

    renderPanel({
      vapidPublicKey: 'key',
      support: 'supported'
    })
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('push.sendTest')
      })
    )

    expect((await screen.findByRole('status')).textContent).toBe(
      tk('push.testSent', {
        count: 2
      })
    )
    const request = fetchMock.mock.calls[0][0] as Request
    expect(request.method).toBe('POST')
    expect(request.url).toBe('https://api.test/api/v1/push/test')
  })
})
