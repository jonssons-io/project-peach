// @vitest-environment jsdom
import { QueryClientProvider } from '@tanstack/react-query'
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { client } from '@/api/generated/client.gen'
import { getContext } from '@/integrations/tanstack-query/root-provider'
import { tk } from '@/test/tk'
import { ShoppingPage } from './ShoppingPage'

vi.mock('@clerk/react', () => ({
  // Signed out: no push connection in these tests (see useShoppingLists.test).
  useAuth: () => ({
    isSignedIn: false
  }),
  getToken: async () => undefined,
  useUser: () => ({
    user: {
      id: 'member-1'
    }
  })
}))

vi.mock('@tanstack/react-router', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@tanstack/react-router')>()),
  Link: ({ children }: { children: React.ReactNode }) => (
    <a href="/">{children}</a>
  )
}))

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: {
      'content-type': 'application/json'
    }
  })

/** Answers the shopping lists with `listsAnswer`, the categories with []. */
function serve(listsAnswer: () => Response | Promise<Response>) {
  const calls: string[] = []
  client.setConfig({
    baseUrl: 'http://backend.test',
    fetch: async (input: RequestInfo | URL) => {
      const path = new URL(String((input as Request).url ?? input)).pathname
      calls.push(path)
      return path.endsWith('/shopping-lists') ? listsAnswer() : json([])
    }
  })
  return calls
}

function renderPage() {
  const { queryClient } = getContext()
  return render(
    <QueryClientProvider client={queryClient}>
      <ShoppingPage onSelectList={() => {}} />
    </QueryClientProvider>
  )
}

afterEach(cleanup)

describe('ShoppingPage when the lists fail to load (#226)', () => {
  it.each([
    404,
    405,
    501,
    500
  ])('shows an error and "Försök igen" at once for a %i', async (status) => {
    const calls = serve(() =>
      json(
        {
          detail: 'Not Found'
        },
        status
      )
    )
    renderPage()

    expect(
      await screen.findByText(tk('shopping.page.loadFailed'), undefined, {
        timeout: 1500
      })
    ).toBeTruthy()
    expect(
      screen.getByRole('button', {
        name: tk('common.retry')
      })
    ).toBeTruthy()
    expect(screen.queryByText(tk('shopping.page.loading'))).toBeNull()
    // The server's answer isn't asked for again before the user retries.
    expect(
      calls.filter((path) => path.endsWith('/shopping-lists'))
    ).toHaveLength(1)
  })

  it('shows an error when the server can not be reached', async () => {
    serve(() => {
      throw new TypeError('Failed to fetch')
    })
    renderPage()

    expect(
      await screen.findByText(tk('shopping.page.loadFailed'), undefined, {
        timeout: 15000
      })
    ).toBeTruthy()
  }, 20000)

  it('fetches again on "Försök igen" and shows the lists when it works', async () => {
    let failing = true
    const calls = serve(() =>
      failing
        ? json(
            {
              detail: 'Not Found'
            },
            404
          )
        : json([])
    )
    renderPage()
    const retry = await screen.findByRole('button', {
      name: tk('common.retry')
    })

    failing = false
    fireEvent.click(retry)

    await waitFor(() =>
      expect(screen.queryByText(tk('shopping.page.loadFailed'))).toBeNull()
    )
    expect(screen.getByText(tk('shopping.page.noLists'))).toBeTruthy()
    expect(
      calls.filter((path) => path.endsWith('/shopping-lists'))
    ).toHaveLength(2)
  })
})

describe('ShoppingPage when only the store categories fail to load (#226)', () => {
  it('shows the lists with a message and a retry for the categories', async () => {
    client.setConfig({
      baseUrl: 'http://backend.test',
      fetch: async (input: RequestInfo | URL) =>
        new URL(String((input as Request).url ?? input)).pathname.endsWith(
          '/shopping-lists'
        )
          ? json([])
          : json(
              {
                detail: 'Not Found'
              },
              404
            )
    })
    renderPage()

    expect(
      await screen.findByText(tk('shopping.page.categoriesFailed'))
    ).toBeTruthy()
    expect(await screen.findByText(tk('shopping.page.noLists'))).toBeTruthy()
  })
})

describe('ShoppingPage with a list with no plan and a row without an amount (#289)', () => {
  const noPlanList = {
    id: 'hand-1',
    planId: null,
    kind: 'perishables',
    shoppingDay: '2027-03-06',
    firstDay: '2027-03-06',
    lastDay: '2027-03-12',
    finished: false,
    stillShopping: [],
    items: [
      {
        id: 'i1',
        ingredientId: 'ing-broccoli',
        name: 'Broccoli',
        amount: null,
        unit: null,
        storeCategoryId: null,
        status: 'toBuy',
        atHomeAmount: null
      },
      {
        id: 'i2',
        ingredientId: 'ing-pasta',
        name: 'Pasta',
        amount: 500,
        unit: 'g',
        storeCategoryId: null,
        status: 'toBuy',
        atHomeAmount: null
      }
    ]
  }

  it('shows the list like any other, without saying it holds only fresh goods', async () => {
    serve(() =>
      json([
        noPlanList
      ])
    )
    renderPage()

    expect(await screen.findByText('Broccoli')).toBeTruthy()
    expect(screen.getByText('Pasta')).toBeTruthy()
    expect(
      screen.getByText((text) =>
        text.includes('shopping.list.descriptionNoPlan')
      )
    ).toBeTruthy()
    expect(
      screen.queryByText((text) =>
        text.includes('shopping.list.descriptionPerishables')
      )
    ).toBeNull()
  })

  it('has no "Har en del" on the row without an amount in Inventera', async () => {
    serve(() =>
      json([
        noPlanList
      ])
    )
    renderPage()
    await screen.findByText('Broccoli')

    fireEvent.click(screen.getByLabelText(tk('shopping.mode.inventory')))

    expect(await screen.findByText('Broccoli')).toBeTruthy()
    const part = screen.getAllByRole('button', {
      name: (name) => name.startsWith('shopping.inventory.partLabel')
    })
    // Only the row with an amount (Pasta) can be partly at home.
    expect(part).toHaveLength(1)
    expect(part[0].getAttribute('aria-label')).toContain('Pasta')
  })
})
