// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { client } from '@/api/generated/client.gen'
import { tk } from '@/test/tk'
import { PushPanel } from './PushPanel'
import { ThawReminders } from './ThawReminders'

function renderWithClient(ui: React.ReactNode) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false
      },
      mutations: {
        retry: false
      }
    }
  })
  return render(
    <QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>
  )
}

function fakeServer(initial: boolean, putStatus = 200) {
  let enabled = initial
  const saved: unknown[] = []
  const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
    const request = new Request(input as RequestInfo, init)
    if (request.method === 'PUT') {
      if (putStatus !== 200)
        return new Response('{}', {
          status: putStatus
        })
      const body = (await request.json()) as {
        enabled: boolean
      }
      saved.push(body)
      enabled = body.enabled
    }
    return Response.json({
      enabled
    })
  })
  client.setConfig({
    baseUrl: 'https://api.test',
    fetch: fetchMock
  })
  return {
    fetchMock,
    saved
  }
}

afterEach(() => {
  cleanup()
})

describe('ThawReminders', () => {
  it('shows the saved choice and the times the reminders come', async () => {
    fakeServer(true)
    renderWithClient(<ThawReminders />)
    const toggle = await screen.findByRole('switch', {
      name: tk('push.thaw.label')
    })
    await vi.waitFor(() =>
      expect(toggle.getAttribute('aria-checked')).toBe('true')
    )
    expect(screen.getByText(tk('push.thaw.description'))).toBeTruthy()
  })

  it('turns the reminders off for the member with a PUT', async () => {
    const { saved } = fakeServer(true)
    renderWithClient(<ThawReminders />)
    const toggle = await screen.findByRole('switch')
    await vi.waitFor(() =>
      expect(toggle.getAttribute('aria-checked')).toBe('true')
    )

    fireEvent.click(toggle)

    await vi.waitFor(() =>
      expect(toggle.getAttribute('aria-checked')).toBe('false')
    )
    await vi.waitFor(() => expect(saved.length).toBe(1))
    expect(saved).toEqual([
      {
        enabled: false
      }
    ])
  })

  it('puts the switch back and says so when saving fails', async () => {
    fakeServer(true, 500)
    renderWithClient(<ThawReminders />)
    const toggle = await screen.findByRole('switch')
    await vi.waitFor(() =>
      expect(toggle.getAttribute('aria-checked')).toBe('true')
    )

    fireEvent.click(toggle)

    expect((await screen.findByRole('alert')).textContent).toBe(
      tk('push.thaw.saveFailed')
    )
    expect(toggle.getAttribute('aria-checked')).toBe('true')
  })
})

describe('PushPanel and the reminder switches', () => {
  it('shows the switches only when notifications are on for the device', async () => {
    fakeServer(true)
    const { unmount } = renderWithClient(
      <PushPanel
        vapidPublicKey="key"
        support="supported"
        deviceOn={false}
      />
    )
    expect(screen.queryByRole('switch')).toBeNull()
    unmount()

    renderWithClient(
      <PushPanel
        vapidPublicKey="key"
        support="supported"
        deviceOn
      />
    )
    expect(screen.getAllByRole('switch')).toHaveLength(2)
  })

  it('keeps the thaw switch working when the freezer one cannot be read', async () => {
    client.setConfig({
      baseUrl: 'https://api.test',
      fetch: async (input) =>
        (input as Request).url.endsWith('/freezer-reminders')
          ? Response.json(
              {},
              {
                status: 404
              }
            )
          : Response.json({
              enabled: true
            })
    })
    renderWithClient(
      <PushPanel
        vapidPublicKey="key"
        support="supported"
        deviceOn
      />
    )
    expect((await screen.findByRole('alert')).textContent).toBe(
      tk('push.freezer.loadFailed')
    )
    const thaw = screen.getByRole('switch', {
      name: tk('push.thaw.label')
    })
    expect(thaw.getAttribute('aria-checked')).toBe('true')
    expect(thaw.hasAttribute('disabled')).toBe(false)
  })
})
