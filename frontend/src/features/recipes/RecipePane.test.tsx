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
import { createRecipeMockHandler } from './mock-api'
import { RecipePane } from './RecipePane'

// Tested against the provisional mock backends, which also checks that the
// request paths in api.ts match what the mocks serve.
function mockBackend() {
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
}

function renderPage(recipeId: string) {
  const callbacks = {
    onEdit: vi.fn(),
    onStopEditing: vi.fn(),
    onClose: vi.fn()
  }
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false
      }
    }
  })
  render(
    <QueryClientProvider client={queryClient}>
      <RecipePane
        recipeId={recipeId}
        editing={false}
        {...callbacks}
      />
    </QueryClientProvider>
  )
  return callbacks
}

afterEach(() => {
  cleanup()
})

describe('RecipePane', () => {
  it('rescales every amount when the servings change', async () => {
    mockBackend()
    renderPage('rec-flaskfile')

    const servings = (await screen.findByLabelText(
      'portioner'
    )) as HTMLSelectElement
    expect(servings.value).toBe('4')
    expect(await screen.findByText('600 g')).toBeTruthy()
    expect(screen.getByText('300 ml')).toBeTruthy()

    fireEvent.change(servings, {
      target: {
        value: '3'
      }
    })
    expect(screen.getByText('450 g')).toBeTruthy()
    expect(screen.getByText('225 ml')).toBeTruthy()
    expect(screen.getByText('300 g')).toBeTruthy()

    fireEvent.click(
      screen.getByRole('button', {
        name: 'Tillbaka till 4'
      })
    )
    expect(screen.getByText('600 g')).toBeTruthy()
  })

  it('rounds pieces to halves', async () => {
    mockBackend()
    renderPage('rec-wraps')
    const servings = await screen.findByLabelText('portioner')
    expect(await screen.findByText('4 st')).toBeTruthy()
    fireEvent.change(servings, {
      target: {
        value: '3'
      }
    })
    expect(screen.getByText('6 st')).toBeTruthy()
    fireEvent.change(servings, {
      target: {
        value: '1'
      }
    })
    expect(screen.getByText('2 st')).toBeTruthy()
    expect(screen.getByText('70 g')).toBeTruthy()
  })

  it('asks for edit mode from the pen button', async () => {
    mockBackend()
    const { onEdit } = renderPage('rec-wraps')
    fireEvent.click(
      await screen.findByRole('button', {
        name: 'Redigera receptet'
      })
    )
    expect(onEdit).toHaveBeenCalled()
  })

  it('deletes the recipe after confirming, then closes', async () => {
    mockBackend()
    const { onClose } = renderPage('rec-wraps')
    fireEvent.click(
      await screen.findByRole('button', {
        name: 'Ta bort receptet'
      })
    )
    fireEvent.click(
      await screen.findByRole('button', {
        name: 'Ta bort'
      })
    )
    await waitFor(() => expect(onClose).toHaveBeenCalled())
  })
})
