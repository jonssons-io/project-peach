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
import { client } from '@/api/generated/client.gen'
import { createMockHandler } from '@/features/ingredients/mock-api'
import { tk } from '@/test/tk'
import type { RecipeDraft } from './api'
import { ImportDrawer } from './ImportDrawer'
import { createRecipeMockHandler } from './mock-api'

function renderDrawer() {
  const handlers = [
    createMockHandler(),
    createRecipeMockHandler()
  ]
  client.setConfig({
    baseUrl: 'https://api.test',
    fetch: vi.fn<typeof fetch>(async (input) => {
      for (const handle of handlers) {
        const response = await handle((input as Request).clone())
        if (response) return response
      }
      return new Response(null, {
        status: 404
      })
    })
  })
  const onDraft = vi.fn<(draft: RecipeDraft) => void>()
  render(
    <QueryClientProvider
      client={
        new QueryClient({
          defaultOptions: {
            queries: {
              retry: false
            },
            mutations: {
              retry: false
            }
          }
        })
      }
    >
      <ImportDrawer
        open
        onOpenChange={() => {}}
        onDraft={onDraft}
      />
    </QueryClientProvider>
  )
  return {
    onDraft
  }
}

const link = () =>
  screen.getByLabelText(new RegExp(`^${tk('recipes.import.url.label')}`))

function submit(url: string) {
  fireEvent.change(link(), {
    target: {
      value: url
    }
  })
  fireEvent.click(
    screen.getByRole('button', {
      name: tk('recipes.import.submit')
    })
  )
}

afterEach(() => {
  cleanup()
})

describe('ImportDrawer', () => {
  it('asks for a link that starts with http or https', async () => {
    renderDrawer()
    submit('www.ica.se/recept')
    expect(
      await screen.findByText(tk('recipes.import.url.invalid'))
    ).toBeTruthy()
  })

  it('hands the draft over for review', async () => {
    const { onDraft } = renderDrawer()
    submit('https://www.ica.se/recept/pasta')
    await waitFor(() => expect(onDraft).toHaveBeenCalled())
    expect(onDraft.mock.calls[0][0]).toMatchObject({
      sourceUrl: 'https://www.ica.se/recept/pasta',
      name: expect.any(String)
    })
  })

  it('says it could not read the page, and goes on by hand with the link kept', async () => {
    const { onDraft } = renderDrawer()
    submit('https://www.coop.se/recept/pasta')
    expect(
      await screen.findByText(tk('recipes.import.errors.unreadable'))
    ).toBeTruthy()
    expect(onDraft).not.toHaveBeenCalled()
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('recipes.import.errors.manual')
      })
    )
    expect(onDraft).toHaveBeenCalledWith(
      expect.objectContaining({
        sourceUrl: 'https://www.coop.se/recept/pasta',
        lines: []
      })
    )
  })

  it('has its own text for a link that is not allowed', async () => {
    renderDrawer()
    submit('http://localhost/recept')
    expect(
      await screen.findByText(tk('recipes.import.errors.linkNotAllowed'))
    ).toBeTruthy()
  })
})
