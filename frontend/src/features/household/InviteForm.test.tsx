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
import { emailError, InviteForm } from './MembersDrawer'

const emailInput = () => screen.getByLabelText(/^Bjud in med e-post[*]?$/)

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
  fireEvent.change(emailInput(), {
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
    expect(emailInput()).toHaveProperty('value', '')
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

  it('does not send an invalid address', async () => {
    const onInvite = vi.fn().mockResolvedValue(undefined)
    renderForm(onInvite)

    submit('partner')

    expect(
      await screen.findByText(
        'Ange en hel e-postadress, t.ex. namn@exempel.se.'
      )
    ).toBeTruthy()
    expect(onInvite).not.toHaveBeenCalled()
  })
})

describe('emailError', () => {
  it('accepts an email address', () => {
    expect(emailError(' partner@example.com ')).toBeUndefined()
  })

  it('asks for a value when empty', () => {
    expect(emailError('  ')).toBe('Fyll i en e-postadress.')
  })

  it('rejects a partial address', () => {
    expect(emailError('partner@example')).toBe(
      'Ange en hel e-postadress, t.ex. namn@exempel.se.'
    )
  })
})
