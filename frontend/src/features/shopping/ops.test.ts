import { describe, expect, it } from 'vitest'
import { CAT_HYGIENE } from '@/api/mock-ids'
import type { ShoppingItem, ShoppingItemStatus, ShoppingList } from './api'
import { amountToBuy, applyOp, applyOps } from './ops'

function item(
  id: string,
  status: ShoppingItemStatus = 'toBuy',
  amount: number | null = 100,
  atHomeAmount: number | null = null
): ShoppingItem {
  return {
    id,
    ingredientId: `ing-${id}`,
    name: id,
    amount,
    unit: 'g',
    storeCategoryId: null,
    status,
    atHomeAmount,
    previouslyBought: false
  }
}

function list(id: string, items: ShoppingItem[]): ShoppingList {
  return {
    id,
    planId: 'p',
    kind: id === 'big' ? 'big' : 'perishables',
    shoppingDay: '2026-12-19',
    firstDay: '2026-12-20',
    lastDay: '2026-12-25',
    items,
    finished: false,
    stillShopping: []
  }
}

const statuses = (lists: ShoppingList[]) =>
  Object.fromEntries(
    lists.map((l) => [
      l.id,
      l.items.map((i) => `${i.id}:${i.status}`)
    ])
  )

describe('applyOp', () => {
  const lists = [
    list('big', [
      item('bacon'),
      item('milk', 'inBasket'),
      item('salt', 'haveAtHome'),
      item('cream', 'nextTime'),
      item('pasta', 'toBuy', 1000, 800)
    ]),
    list('week2', [
      item('broccoli'),
      item('bacon', 'inBasket', 50),
      item('rice', 'haveAtHome')
    ])
  ]

  it('sets a status, the last change winning', () => {
    const after = applyOps(lists, [
      {
        type: 'status',
        listId: 'big',
        itemId: 'bacon',
        status: 'inBasket'
      },
      {
        type: 'status',
        listId: 'big',
        itemId: 'bacon',
        status: 'nextTime'
      }
    ])
    expect(after[0].items[0].status).toBe('nextTime')
  })

  it('confirming the inventory removes what is at home on every list, and takes partial amounts off', () => {
    const after = applyOp(lists, {
      type: 'confirmInventory'
    })
    expect(statuses(after)).toEqual({
      big: [
        'bacon:toBuy',
        'milk:inBasket',
        'cream:nextTime',
        'pasta:toBuy'
      ],
      week2: [
        'broccoli:toBuy',
        'bacon:inBasket'
      ]
    })
    expect(after[0].items[3]).toEqual(item('pasta', 'toBuy', 200))
  })

  it('finishing removes the basket and puts next time back, leaving home', () => {
    expect(
      statuses(
        applyOp(lists, {
          type: 'finish',
          listId: 'big',
          inBasket: [],
          forEveryone: false
        })
      ).big
    ).toEqual([
      'bacon:toBuy',
      'salt:haveAtHome',
      'cream:toBuy',
      'pasta:toBuy'
    ])
  })

  it('keeps an emptied list, marked finished', () => {
    const [done] = applyOp(
      [
        list('big', [
          item('milk', 'inBasket')
        ])
      ],
      {
        type: 'finish',
        listId: 'big',
        inBasket: [],
        forEveryone: false
      }
    )
    expect(done.items).toEqual([])
    expect(done.finished).toBe(true)
  })

  it('sets the amount found at home, and what is left to buy follows', () => {
    const [big] = applyOp(lists, {
      type: 'atHome',
      listId: 'big',
      itemId: 'bacon',
      amount: 30
    })
    expect(amountToBuy(big.items[0])).toBe(70)
  })

  it('clears the amount found at home with null or 0 (#286)', () => {
    const set = applyOp(lists, {
      type: 'atHome',
      listId: 'big',
      itemId: 'bacon',
      amount: 30
    })
    const [big] = applyOp(set, {
      type: 'atHome',
      listId: 'big',
      itemId: 'bacon',
      amount: 0
    })
    expect(big.items[0].atHomeAmount).toBeNull()
  })

  it('moves an item, merging it with the same ingredient to buy', () => {
    const after = applyOp(lists, {
      type: 'move',
      listId: 'big',
      itemId: 'bacon',
      toListId: 'week2'
    })
    expect(after[0].items.map((i) => i.id)).not.toContain('bacon')
    expect(after[1].items[1]).toEqual(item('bacon', 'toBuy', 150))
  })

  it('adds a moved item as its own row, to buy, when it is new there', () => {
    const after = applyOp(lists, {
      type: 'move',
      listId: 'big',
      itemId: 'cream',
      toListId: 'week2'
    })
    expect(after[1].items.at(-1)).toEqual(item('cream'))
  })

  const bought = (id: string, amount = 100): ShoppingItem => ({
    ...item(id, 'toBuy', amount),
    previouslyBought: true
  })

  it('moves a previously bought row as its own row, with its id, never merged', () => {
    const withBought = [
      list('big', [
        {
          ...bought('bacon', 30),
          id: 'bacon-bought'
        }
      ]),
      list('week2', [
        item('bacon', 'toBuy', 50),
        {
          ...bought('bacon', 20),
          id: 'other-bought'
        }
      ])
    ]
    const after = applyOp(withBought, {
      type: 'move',
      listId: 'big',
      itemId: 'bacon-bought',
      toListId: 'week2'
    })
    expect(after[1].items).toEqual([
      item('bacon', 'toBuy', 50),
      {
        ...bought('bacon', 20),
        id: 'other-bought'
      },
      {
        ...bought('bacon', 30),
        id: 'bacon-bought'
      }
    ])
  })

  it('never merges an ordinary row into a previously bought row', () => {
    const withBought = [
      list('big', [
        item('bacon', 'toBuy', 50)
      ]),
      list('week2', [
        bought('bacon', 20)
      ])
    ]
    const after = applyOp(withBought, {
      type: 'move',
      listId: 'big',
      itemId: 'bacon',
      toListId: 'week2'
    })
    expect(after[1].items).toEqual([
      bought('bacon', 20),
      item('bacon', 'toBuy', 50)
    ])
  })

  const extra = {
    id: 'x1',
    name: 'Tandkräm',
    amount: null,
    unit: null,
    storeCategoryId: CAT_HYGIENE
  }

  it('adds an extra item to buy, once even when sent twice', () => {
    const add = {
      type: 'add',
      listId: 'week2',
      item: extra
    } as const
    const after = applyOps(lists, [
      add,
      add
    ])
    expect(after[1].items.filter((i) => i.id === 'x1')).toEqual([
      {
        ...extra,
        ingredientId: null,
        status: 'toBuy',
        atHomeAmount: null,
        previouslyBought: false
      }
    ])
  })

  it('adding to a finished list opens it again', () => {
    const [opened] = applyOp(
      [
        {
          ...list('big', []),
          finished: true
        }
      ],
      {
        type: 'add',
        listId: 'big',
        item: extra
      }
    )
    expect(opened.finished).toBe(false)
  })

  it('removes an extra item, even one added offline, but never a recipe item', () => {
    const after = applyOps(lists, [
      {
        type: 'add',
        listId: 'big',
        item: extra
      },
      {
        type: 'remove',
        listId: 'big',
        itemId: 'x1'
      },
      {
        type: 'remove',
        listId: 'big',
        itemId: 'bacon'
      }
    ])
    expect(after[0].items.map((i) => i.id)).toEqual(
      lists[0].items.map((i) => i.id)
    )
  })

  it('moves an extra item as its own row, never merged', () => {
    const after = applyOps(lists, [
      {
        type: 'add',
        listId: 'big',
        item: extra
      },
      {
        type: 'add',
        listId: 'week2',
        item: {
          ...extra,
          id: 'x2'
        }
      },
      {
        type: 'move',
        listId: 'big',
        itemId: 'x1',
        toListId: 'week2'
      }
    ])
    expect(after[1].items.map((i) => i.id).slice(-2)).toEqual([
      'x2',
      'x1'
    ])
  })

  it('ignores changes to lists or items that are gone', () => {
    expect(
      applyOp(lists, {
        type: 'move',
        listId: 'big',
        itemId: 'bacon',
        toListId: 'gone'
      })
    ).toBe(lists)
    expect(
      applyOp(lists, {
        type: 'finish',
        listId: 'gone',
        inBasket: [],
        forEveryone: false
      })
    ).toBe(lists)
  })
})

describe('finishing a shared basket (#168)', () => {
  const anna = {
    memberId: 'anna',
    name: 'Anna'
  }
  const me = {
    memberId: 'me',
    name: 'Du'
  }
  const shared = [
    {
      ...list('big', [
        item('bacon'),
        item('milk', 'inBasket'),
        item('cream', 'nextTime')
      ]),
      stillShopping: [
        me,
        anna
      ]
    }
  ]

  it('puts my basket in the shared one and waits for the others', () => {
    const [after] = applyOp(shared, {
      type: 'finish',
      listId: 'big',
      inBasket: [
        'bacon',
        'gone'
      ],
      forEveryone: false,
      by: 'me'
    })
    expect(
      statuses([
        after
      ]).big
    ).toEqual([
      'bacon:inBasket',
      'milk:inBasket',
      'cream:nextTime'
    ])
    expect(after.stillShopping).toEqual([
      anna
    ])
    expect(after.finished).toBe(false)
  })

  it('buys the basket when the last shopper is done', () => {
    const [after] = applyOp(
      [
        {
          ...shared[0],
          stillShopping: [
            anna
          ]
        }
      ],
      {
        type: 'finish',
        listId: 'big',
        inBasket: [],
        forEveryone: false,
        by: 'anna'
      }
    )
    expect(
      statuses([
        after
      ]).big
    ).toEqual([
      'bacon:toBuy',
      'cream:toBuy'
    ])
    expect(after.stillShopping).toEqual([])
  })

  it('buys the basket for everyone at once', () => {
    const [after] = applyOp(shared, {
      type: 'finish',
      listId: 'big',
      inBasket: [
        'bacon'
      ],
      forEveryone: true,
      by: 'me'
    })
    expect(
      statuses([
        after
      ]).big
    ).toEqual([
      'cream:toBuy'
    ])
    expect(after.stillShopping).toEqual([])
  })
})
