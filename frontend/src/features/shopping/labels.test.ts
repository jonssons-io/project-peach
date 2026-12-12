import { describe, expect, it } from 'vitest'
import { ING_PASTA, ING_SALT } from '@/api/mock-ids'
import type { ShoppingItem, ShoppingList } from './api'
import {
  defaultList,
  formatAmount,
  formatNames,
  formatShoppingDay,
  groupItems,
  inventoryRows,
  listState,
  listTitle,
  othersShopping,
  shareAtHome
} from './labels'

describe('formatNames', () => {
  const shopper = (name: string) => ({
    memberId: name,
    name
  })
  it('joins names the Swedish way', () => {
    expect(formatNames([])).toBe('')
    expect(
      formatNames([
        shopper('Anna')
      ])
    ).toBe('Anna')
    expect(
      formatNames([
        shopper('Anna'),
        shopper('Erik')
      ])
    ).toBe('Anna och Erik')
    expect(
      formatNames([
        shopper('Anna'),
        shopper('Erik'),
        shopper('Bo')
      ])
    ).toBe('Anna, Erik och Bo')
  })
})

describe('othersShopping', () => {
  it('leaves me out, and treats a missing list of shoppers as nobody', () => {
    const base = {
      id: 'l',
      planId: 'p',
      kind: 'big' as const,
      shoppingDay: '2026-12-12',
      firstDay: '2026-12-12',
      lastDay: '2026-12-18',
      items: [],
      finished: false
    }
    expect(othersShopping(base, 'me')).toEqual([])
    expect(
      othersShopping(
        {
          ...base,
          stillShopping: [
            {
              memberId: 'me',
              name: 'Du'
            },
            {
              memberId: 'anna',
              name: 'Anna'
            }
          ]
        },
        'me'
      )
    ).toEqual([
      {
        memberId: 'anna',
        name: 'Anna'
      }
    ])
  })
})

describe('formatAmount', () => {
  it('rounds up to whole units under 100 and to tens under 1000', () => {
    expect(formatAmount(37.2, 'g')).toBe('38 g')
    expect(formatAmount(451, 'g')).toBe('460 g')
    expect(formatAmount(450, 'ml')).toBe('450 ml')
  })

  it('switches to kg and l from 1000, with Swedish decimals', () => {
    expect(formatAmount(1000, 'g')).toBe('1 kg')
    expect(formatAmount(1250, 'g')).toBe('1,25 kg')
    expect(formatAmount(1501, 'ml')).toBe('1,51 l')
  })

  it('rounds pieces up to whole ones', () => {
    expect(formatAmount(2.5, 'pieces')).toBe('3 st')
    expect(formatAmount(8, 'pieces')).toBe('8 st')
  })

  it('shows nothing for a missing amount', () => {
    expect(formatAmount(null, null)).toBe('')
  })
})

function item(overrides: Partial<ShoppingItem>): ShoppingItem {
  return {
    id: overrides.name ?? 'x',
    ingredientId: null,
    name: 'x',
    amount: 1,
    unit: 'pieces',
    storeCategoryId: null,
    status: 'toBuy',
    atHomeAmount: null,
    ...overrides
  }
}

function list(overrides: Partial<ShoppingList>): ShoppingList {
  return {
    id: 'l',
    planId: 'p',
    kind: 'big',
    shoppingDay: '2026-12-19',
    firstDay: '2026-12-20',
    lastDay: '2027-01-02',
    items: [],
    finished: false,
    ...overrides
  }
}

describe('groupItems', () => {
  const categories = [
    {
      id: 'mejeri',
      name: 'Mejeri'
    },
    {
      id: 'chark',
      name: 'Chark'
    }
  ]

  it('groups what is left by category in the store order given (#170), unknown last, and the rest by status', () => {
    const { toBuy: groups, inBasket } = groupItems(
      [
        item({
          name: 'Grädde',
          storeCategoryId: 'mejeri'
        }),
        item({
          name: 'Bacon',
          storeCategoryId: 'chark'
        }),
        item({
          name: 'Toapapper',
          storeCategoryId: 'gone'
        }),
        item({
          name: 'Bröd',
          storeCategoryId: 'chark',
          status: 'inBasket'
        })
      ],
      categories
    )
    expect(
      groups.map((group) => [
        group.category,
        group.items.map((i) => i.name)
      ])
    ).toEqual([
      [
        'Mejeri',
        [
          'Grädde'
        ]
      ],
      [
        'Chark',
        [
          'Bacon'
        ]
      ],
      [
        'Utan kategori',
        [
          'Toapapper'
        ]
      ]
    ])
    expect(inBasket.map((i) => i.name)).toEqual([
      'Bröd'
    ])
  })
})

describe('lists', () => {
  it('names the big list and the weekly ones by week', () => {
    expect(listTitle(list({}))).toBe('Storhandling')
    expect(
      listTitle(
        list({
          kind: 'perishables',
          shoppingDay: '2026-12-26'
        })
      )
    ).toBe('Färskvaror v. 52')
    expect(formatShoppingDay('2026-12-19')).toBe('lör 19 dec')
  })

  it('opens the next list with something to buy', () => {
    const milk = [
      item({
        name: 'Mjölk'
      })
    ]
    const lists = [
      list({
        id: 'a',
        shoppingDay: '2026-12-19',
        items: milk
      }),
      list({
        id: 'empty',
        shoppingDay: '2026-12-26'
      }),
      list({
        id: 'b',
        shoppingDay: '2027-01-02',
        items: milk
      })
    ]
    expect(defaultList(lists, '2026-12-19')?.id).toBe('a')
    expect(defaultList(lists, '2026-12-20')?.id).toBe('b')
    // All days passed: the first with anything left.
    expect(defaultList(lists, '2027-01-05')?.id).toBe('a')
    // Nothing left anywhere: the first day.
    expect(
      defaultList(
        [
          list({
            id: 'x'
          })
        ],
        '2027-01-05'
      )?.id
    ).toBe('x')
    expect(defaultList([], '2027-01-05')).toBeUndefined()
  })
})

describe('inventory', () => {
  const pasta = (id: string, amount: number) =>
    item({
      id,
      ingredientId: ING_PASTA,
      name: 'Pasta',
      amount,
      unit: 'g',
      storeCategoryId: 'skafferi'
    })
  const lists = [
    list({
      id: 'big',
      items: [
        pasta('p1', 600),
        item({
          id: 's1',
          ingredientId: ING_SALT,
          name: 'Salt',
          status: 'haveAtHome'
        })
      ]
    }),
    list({
      id: 'w2',
      kind: 'perishables',
      shoppingDay: '2026-12-26',
      items: [
        pasta('p2', 400),
        item({
          id: 'm2',
          name: 'Mjölk',
          status: 'inBasket'
        })
      ]
    })
  ]
  const categories = [
    {
      id: 'skafferi',
      name: 'Skafferi'
    }
  ]

  it('adds an ingredient up over every list, with the lists it is on', () => {
    const { toBuy, haveAtHome } = inventoryRows(lists, categories)
    expect(toBuy).toHaveLength(1)
    const [row] = toBuy[0].rows
    expect(row.amount).toBe(1000)
    expect(row.entries.map((entry) => entry.list.id)).toEqual([
      'big',
      'w2'
    ])
    // Basket items are the shop's, not the inventory's.
    expect(haveAtHome.map((r) => r.name)).toEqual([
      'Salt'
    ])
  })

  it('shares a partial amount out over the lists, earliest first', () => {
    const [row] = inventoryRows(lists, categories).toBuy[0].rows
    expect(
      shareAtHome(row, 800).map(({ entry, amount }) => [
        entry.item.id,
        amount
      ])
    ).toEqual([
      [
        'p1',
        600
      ],
      [
        'p2',
        200
      ]
    ])
    expect(
      shareAtHome(row, 300).map(({ entry, amount }) => [
        entry.item.id,
        amount
      ])
    ).toEqual([
      [
        'p1',
        300
      ]
    ])
  })

  it('says why a day has nothing to buy', () => {
    expect(listState(list({}))).toBe('Inget att handla')
    expect(
      listState(
        list({
          finished: true
        })
      )
    ).toBe('Klart')
    expect(listState(lists[0])).toBe('1 kvar')
  })
})
