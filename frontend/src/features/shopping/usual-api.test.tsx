// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { registerChangeQueues } from '@/api/change-queue'
import { DroppedChangesNotice } from '@/api/DroppedChangesNotice'
import { client } from '@/api/generated/client.gen'
import { CAT_1 } from '@/api/mock-ids'
import { tk } from '@/test/tk'
import type { ShoppingList } from './api'
import {
  defaultUnit,
  groupUsualItems,
  usualOnList,
  usualToExtraItem
} from './ExtraItemDrawer'
import { toUsualInput } from './UsualItemForm'
import {
  applyUsualOps,
  sameUsualName,
  type UsualItem,
  type UsualOp,
  usualItemChanges
} from './usual-api'

const coffee: UsualItem = {
  id: 'u1',
  name: 'Kaffe',
  storeCategoryId: CAT_1,
  unit: 'g'
}
const soap: UsualItem = {
  id: 'u2',
  name: 'Tvål',
  storeCategoryId: null,
  unit: null
}

describe('applyUsualOps', () => {
  it('adds, renames and removes, sorted A–Ö', () => {
    const items = applyUsualOps(
      [
        coffee
      ],
      [
        {
          type: 'create',
          item: soap
        },
        {
          type: 'update',
          id: 'u1',
          input: {
            name: 'Åtgärd',
            storeCategoryId: null,
            unit: null
          }
        }
      ]
    )
    expect(items.map((item) => item.name)).toEqual([
      'Tvål',
      'Åtgärd'
    ])
    expect(
      applyUsualOps(items, [
        {
          type: 'delete',
          id: 'u2'
        }
      ]).map((item) => item.id)
    ).toEqual([
      'u1'
    ])
  })

  it('ignores a create with an id it already has', () => {
    expect(
      applyUsualOps(
        [
          coffee
        ],
        [
          {
            type: 'create',
            item: {
              ...coffee,
              name: 'Annat'
            }
          }
        ]
      )
    ).toEqual([
      coffee
    ])
  })
})

describe('usual items on a list', () => {
  const list = {
    items: [
      {
        name: 'kaffe'
      }
    ]
  } as ShoppingList

  it('finds the ones already on the list, ignoring case', () => {
    expect(
      usualOnList(list, [
        coffee,
        soap
      ])
    ).toEqual(
      new Set([
        'u1'
      ])
    )
    expect(sameUsualName(' KAFFE ', 'kaffe')).toBe(true)
  })

  it('ticks one on with the amount and unit chosen for this time', () => {
    expect(
      usualToExtraItem(coffee, 'x2', {
        amount: '2,5',
        unit: 'g'
      })
    ).toMatchObject({
      amount: 2.5,
      unit: 'g'
    })
  })

  it('ticks one on as an extra item without an amount', () => {
    expect(usualToExtraItem(coffee, 'x1')).toEqual({
      id: 'x1',
      name: 'Kaffe',
      amount: null,
      unit: null,
      storeCategoryId: CAT_1
    })
  })

  it('starts the unit at the default unit of the item, else pieces', () => {
    expect(defaultUnit(coffee)).toBe('g')
    expect(defaultUnit(soap)).toBe('pieces')
    expect(defaultUnit(undefined)).toBe('pieces')
  })

  it('keeps the unit it was ticked on with, changed for this time only', () => {
    expect(
      usualToExtraItem(coffee, 'x2', {
        amount: '2',
        unit: 'ml'
      })
    ).toMatchObject({
      amount: 2,
      unit: 'ml'
    })
    expect(coffee.unit).toBe('g')
  })
})

describe('toUsualInput', () => {
  it('trims the name and turns no category or unit into null', () => {
    expect(
      toUsualInput({
        name: '  Tvål ',
        storeCategoryId: '',
        unit: ''
      })
    ).toEqual({
      name: 'Tvål',
      storeCategoryId: null,
      unit: null
    })
  })

  it('keeps a chosen unit', () => {
    expect(
      toUsualInput({
        name: 'Mjölk',
        storeCategoryId: '',
        unit: 'ml'
      }).unit
    ).toBe('ml')
  })
})

describe('groupUsualItems', () => {
  it('groups in store order, none last, items on the list last', () => {
    const groups = groupUsualItems(
      [
        soap,
        coffee,
        {
          id: 'u3',
          name: 'Kakao',
          storeCategoryId: CAT_1,
          unit: null
        }
      ],
      [
        {
          id: CAT_1,
          name: 'Skafferi'
        }
      ],
      new Set([
        'u1'
      ])
    )
    expect(groups.map((group) => group.name)).toEqual([
      'Skafferi',
      null
    ])
    expect(groups[0].items.map((item) => item.name)).toEqual([
      'Kakao',
      'Kaffe'
    ])
  })
})

describe('a usual-item change the server turns down (#314)', () => {
  afterEach(() => {
    cleanup()
  })

  /** Sends `op` to a server answering `status`; the notice's text after. */
  async function sendAnswered(op: UsualOp, status: number) {
    client.setConfig({
      baseUrl: 'https://api.test',
      fetch: vi.fn<typeof fetch>(async (input) =>
        (input as Request).method === 'GET'
          ? Response.json([])
          : Response.json(
              {
                status,
                title: 'Problem'
              },
              {
                status
              }
            )
      )
    })
    const queryClient = new QueryClient()
    registerChangeQueues(queryClient, [
      usualItemChanges
    ])
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    )
    render(<DroppedChangesNotice />, {
      wrapper
    })
    await usualItemChanges.add(queryClient, op)
    return screen.queryByRole('status')?.textContent ?? null
  }

  it('says someone else changed the items, for a name another member just took', async () => {
    expect(
      await sendAnswered(
        {
          type: 'create',
          item: coffee
        },
        409
      )
    ).toBe(`${tk('shopping.usual.changeDropped')}${tk('common.close')}`)
  })

  it('counts removing an item that is already gone as done', async () => {
    expect(
      await sendAnswered(
        {
          type: 'delete',
          id: 'u1'
        },
        404
      )
    ).toBeNull()
  })
})
