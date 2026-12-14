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
import { tk } from '@/test/tk'
import type { RecipeDraft } from './api'
import { ImportDrawer } from './ImportDrawer'

const problem = (status: number, code?: string) =>
  Response.json(
    {
      status,
      title: 'Unprocessable Entity',
      code
    },
    {
      status,
      headers: {
        'Content-Type': 'application/problem+json'
      }
    }
  )

/** What the import endpoint answers, by the link sent. */
async function importAnswer(request: Request): Promise<Response> {
  const { url } = (await request.json()) as {
    url: string
  }
  if (url.includes('localhost')) return problem(422, 'linkNotAllowed')
  if (url.includes('coop')) return problem(422, 'pageNotReadable')
  return Response.json({
    name: 'Pasta',
    servings: 4,
    pageServings: 4,
    cookingMinutes: 30,
    instructions: null,
    sourceUrl: url,
    lines: []
  })
}

function renderDrawer() {
  client.setConfig({
    baseUrl: 'https://api.test',
    fetch: vi.fn<typeof fetch>(async (input) =>
      importAnswer((input as Request).clone())
    )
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
