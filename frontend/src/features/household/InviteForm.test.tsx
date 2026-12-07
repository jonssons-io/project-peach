// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { InviteForm } from './MembersDialog'

function renderForm(onInvite: (email: string) => Promise<void>) {
  const queryClient = new QueryClient({
    defaultOptions: {
      mutations: {
        retry: false
      }
    }
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <InviteForm onInvite={onInvite} />
    </QueryClientProvider>
  )
}

function submit(email: string) {
  fireEvent.change(screen.getByLabelText('Bjud in med e-post'), {
    target: {
      value: email
    }
  })
  fireEvent.click(
    screen.getByRole('button', {
      name: 'Skicka inbjudan'
    })
  )
}

afterEach(() => {
  cleanup()
})

describe('InviteForm', () => {
  it('sends the invite and clears the field', async () => {
    const onInvite = vi.fn().mockResolvedValue(undefined)
    renderForm(onInvite)

    submit('  partner@example.com ')

    expect(await screen.findByRole('status')).toHaveProperty(
      'textContent',
      'Inbjudan skickad till partner@example.com.'
    )
    expect(onInvite).toHaveBeenCalledWith('partner@example.com')
    expect(screen.getByLabelText('Bjud in med e-post')).toHaveProperty(
      'value',
      ''
    )
  })

  it('shows an error when the invite fails', async () => {
    const onInvite = vi.fn().mockRejectedValue(new Error('boom'))
    renderForm(onInvite)

    submit('partner@example.com')

    await waitFor(() =>
      expect(screen.getByRole('alert').textContent).toBe(
        'Något gick fel. Försök igen.'
      )
    )
  })
})
