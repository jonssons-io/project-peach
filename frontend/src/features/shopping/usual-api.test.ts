import { describe, expect, it } from 'vitest'
import { CAT_1 } from '@/api/mock-ids'
import type { ShoppingList } from './api'
import {
  groupUsualItems,
  usualOnList,
  usualToExtraItem
} from './ExtraItemDrawer'
import { toUsualInput } from './UsualItemForm'
import { applyUsualOps, sameUsualName, type UsualItem } from './usual-api'

const coffee: UsualItem = {
  id: 'u1',
  name: 'Kaffe',
  storeCategoryId: CAT_1
}
const soap: UsualItem = {
  id: 'u2',
  name: 'Tvål',
  storeCategoryId: null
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
            storeCategoryId: null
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
})

describe('toUsualInput', () => {
  it('trims the name and turns no category into null', () => {
    expect(
      toUsualInput({
        name: '  Tvål ',
        storeCategoryId: ''
      })
    ).toEqual({
      name: 'Tvål',
      storeCategoryId: null
    })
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
          storeCategoryId: CAT_1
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
