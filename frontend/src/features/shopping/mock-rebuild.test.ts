import { describe, expect, it } from 'vitest'
import { stableId } from '@/api/mock-ids'
import type { ShoppingItem, ShoppingList } from './api'
import { newLedger, newlyAdded, rebuildLists, recordOp } from './mock-rebuild'
import { applyOp } from './ops'

function item(
  listId: string,
  ingredientId: string,
  amount: number,
  extra: Partial<ShoppingItem> = {}
): ShoppingItem {
  return {
    // The rebuild's ids are the mock's stable UUIDs (#310).
    id: stableId(`${listId}-${ingredientId}`),
    ingredientId,
    name: ingredientId,
    amount,
    unit: 'g',
    storeCategoryId: null,
    status: 'toBuy',
    atHomeAmount: null,
    previouslyBought: false,
    ...extra
  }
}

function list(
  id: string,
  shoppingDay: string,
  items: ShoppingItem[]
): ShoppingList {
  return {
    id,
    planId: 'plan',
    kind: id === 'big' ? 'big' : 'perishables',
    shoppingDay,
    firstDay: shoppingDay,
    lastDay: shoppingDay,
    items,
    finished: false,
    stillShopping: []
  }
}

const TODAY = '2026-12-14'
/** Pasta and rice keep; everything else is fresh. */
const isFresh = (id: string) => id !== 'pasta' && id !== 'rice'

describe('rebuildLists', () => {
  it('sets a list still to shop to the new plan, keeping rows and state', () => {
    const lists = [
      list('big', '2026-12-19', [
        item('big', 'chicken', 500, {
          status: 'nextTime'
        }),
        item('big', 'cream', 200),
        {
          ...item('big', 'x', 0),
          ingredientId: null,
          name: 'Tandkräm',
          amount: null
        }
      ])
    ]
    const target = [
      list('big', '2026-12-19', [
        item('big', 'chicken', 800),
        item('big', 'beef', 400)
      ])
    ]
    const { lists: rebuilt, unused } = rebuildLists({
      lists,
      target,
      ledger: newLedger(),
      today: TODAY,
      isFresh
    })
    expect(rebuilt[0].items).toEqual([
      item('big', 'chicken', 800, {
        status: 'nextTime'
      }),
      lists[0].items[2],
      item('big', 'beef', 400)
    ])
    expect(unused.size).toBe(0)
  })

  it('takes what the inventory found at home off a rebuilt row', () => {
    const ledger = newLedger()
    const before = [
      list('big', '2026-12-19', [
        item('big', 'pasta', 1000, {
          atHomeAmount: 800
        })
      ])
    ]
    recordOp(ledger, before, {
      type: 'confirmInventory'
    })
    const lists = applyOp(before, {
      type: 'confirmInventory'
    })
    const { lists: rebuilt } = rebuildLists({
      lists,
      target: [
        list('big', '2026-12-19', [
          item('big', 'pasta', 1500)
        ])
      ],
      ledger,
      today: TODAY,
      isFresh
    })
    expect(rebuilt[0].items[0].amount).toBe(700)
  })

  it('after a shop, puts what is missing back on that list and reports what is left over', () => {
    const ledger = newLedger()
    const shopping = [
      list('big', '2026-12-12', [
        item('big', 'chicken', 1000, {
          status: 'inBasket'
        })
      ]),
      list('week', '2026-12-19', [])
    ]
    recordOp(ledger, shopping, {
      type: 'finish',
      listId: 'big',
      inBasket: [],
      forEveryone: false
    })
    const lists = applyOp(shopping, {
      type: 'finish',
      listId: 'big',
      inBasket: [],
      forEveryone: false
    })
    // The chicken dinner is replaced by a beef one.
    const { lists: rebuilt, unused } = rebuildLists({
      lists,
      target: [
        list('big', '2026-12-12', [
          item('big', 'beef', 600)
        ]),
        list('week', '2026-12-19', [])
      ],
      ledger,
      today: TODAY,
      isFresh
    })
    expect(rebuilt[0].items).toEqual([
      item('big', 'beef', 600)
    ])
    expect(rebuilt[1].items).toEqual([])
    expect(unused).toEqual(
      new Map([
        [
          'chicken',
          1000
        ]
      ])
    )
  })

  it('counts nothing as unused when a dinner that was not bought for is dropped', () => {
    const { unused, lists: rebuilt } = rebuildLists({
      lists: [
        list('big', '2026-12-12', [
          item('big', 'chicken', 500, {
            status: 'nextTime'
          })
        ])
      ],
      target: [
        list('big', '2026-12-12', [])
      ],
      ledger: newLedger(),
      today: TODAY,
      isFresh
    })
    expect(rebuilt[0].items).toEqual([])
    expect(unused.size).toBe(0)
  })
})

describe('a dinner moved to a later week after the shop', () => {
  // Spaghetti (tomatoes and pasta, both bought) moves from week 1 to 2.
  function moved() {
    const ledger = newLedger()
    const shopping = [
      list('big', '2026-12-12', [
        item('big', 'tomato', 400, {
          status: 'inBasket'
        }),
        item('big', 'pasta', 500, {
          status: 'inBasket'
        })
      ]),
      list('week', '2026-12-19', [])
    ]
    recordOp(ledger, shopping, {
      type: 'finish',
      listId: 'big',
      inBasket: [],
      forEveryone: false
    })
    const target = [
      // The big list buys dry goods for the whole plan, so pasta stays.
      list('big', '2026-12-12', [
        item('big', 'pasta', 500)
      ]),
      list('week', '2026-12-19', [
        item('week', 'tomato', 400)
      ])
    ]
    const rebuilt = rebuildLists({
      lists: applyOp(shopping, {
        type: 'finish',
        listId: 'big',
        inBasket: [],
        forEveryone: false
      }),
      target,
      ledger,
      today: TODAY,
      isFresh
    })
    return {
      ledger,
      target,
      rebuilt
    }
  }

  it('puts the fresh goods on the later list, marked as bought before', () => {
    const { rebuilt } = moved()
    expect(rebuilt.lists[1].items).toEqual([
      {
        ...item('week', 'tomato', 400),
        id: stableId('week-tomato-bought'),
        previouslyBought: true
      }
    ])
    expect(rebuilt.mayGoStale).toEqual(
      new Map([
        [
          'tomato',
          400
        ]
      ])
    )
    // Neither the tomatoes nor the pasta are left over.
    expect(rebuilt.unused.size).toBe(0)
  })

  it('keeps a previously bought row ticked as at home away', () => {
    const { ledger, target, rebuilt } = moved()
    let lists = applyOp(rebuilt.lists, {
      type: 'status',
      listId: 'week',
      itemId: stableId('week-tomato-bought'),
      status: 'haveAtHome'
    })
    recordOp(ledger, lists, {
      type: 'confirmInventory'
    })
    lists = applyOp(lists, {
      type: 'confirmInventory'
    })
    const again = rebuildLists({
      lists,
      target,
      ledger,
      today: TODAY,
      isFresh
    })
    expect(again.lists[1].items).toEqual([])
    expect(again.mayGoStale.size).toBe(0)
    expect(again.unused.size).toBe(0)
  })
})

describe('a dinner moved into a week already shopped', () => {
  it("puts what it needs back on that week's list, to buy", () => {
    const ledger = newLedger()
    const shopping = [
      list('big', '2026-12-12', [
        item('big', 'pasta', 500, {
          status: 'inBasket'
        })
      ]),
      list('week', '2026-12-19', [
        item('week', 'cream', 200)
      ])
    ]
    recordOp(ledger, shopping, {
      type: 'finish',
      listId: 'big',
      inBasket: [],
      forEveryone: false
    })
    // The cream dinner swaps into week 1, the pasta dinner into week 2.
    const { lists: rebuilt } = rebuildLists({
      lists: applyOp(shopping, {
        type: 'finish',
        listId: 'big',
        inBasket: [],
        forEveryone: false
      }),
      // The big list buys dry goods for the whole plan, so pasta stays.
      target: [
        list('big', '2026-12-12', [
          item('big', 'pasta', 500),
          item('big', 'cream', 200)
        ]),
        list('week', '2026-12-19', [])
      ],
      ledger,
      today: TODAY,
      isFresh
    })
    expect(rebuilt[0].finished).toBe(false)
    expect(rebuilt[0].items).toEqual([
      item('big', 'cream', 200)
    ])
    expect(rebuilt[1].items).toEqual([])

    // Swapped back: the cream is off the list, and it's done again.
    const back = rebuildLists({
      lists: rebuilt,
      target: [
        list('big', '2026-12-12', [
          item('big', 'pasta', 500)
        ]),
        list('week', '2026-12-19', [
          item('week', 'cream', 200)
        ])
      ],
      ledger,
      today: TODAY,
      isFresh
    })
    expect(back.lists[0]).toMatchObject({
      items: [],
      finished: true
    })
    expect(back.lists[1].items).toEqual([
      item('week', 'cream', 200)
    ])
    expect(back.mayGoStale.size).toBe(0)
    expect(back.unused.size).toBe(0)
  })
})

describe('newlyAdded', () => {
  it('lists only what became unused with this change', () => {
    const meta = (id: string) => ({
      name: id === 'chicken' ? 'Kycklingfilé' : 'Grädde',
      unit: 'g' as const,
      storeCategoryId: null
    })
    expect(
      newlyAdded(
        new Map([
          [
            'chicken',
            500
          ]
        ]),
        new Map([
          [
            'chicken',
            500
          ],
          [
            'cream',
            200
          ]
        ]),
        meta
      )
    ).toEqual([
      {
        ingredientId: 'cream',
        name: 'Grädde',
        amount: 200,
        unit: 'g'
      }
    ])
  })
})
