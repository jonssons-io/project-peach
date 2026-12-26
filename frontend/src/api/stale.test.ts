// What a change makes stale (#326): the map, as the app's QueryClient applies
// it to any mutation that names its kind.
import { MutationObserver, type QueryClient } from '@tanstack/react-query'
import { describe, expect, it, vi } from 'vitest'
import { createQueryClient } from '@/integrations/tanstack-query/root-provider'
import {
  afterQueueDrain,
  type Cached,
  type Change,
  cachedKeys,
  dirtiedBy
} from './stale'

const ALL = Object.keys(cachedKeys) as Cached[]

/** A client with one cached query under every root, all fresh. */
function cachedEverything(): QueryClient {
  const queryClient = createQueryClient()
  for (const cached of ALL) {
    queryClient.setQueryData(
      [
        ...cachedKeys[cached],
        'some-range'
      ],
      []
    )
  }
  return queryClient
}

const staleIn = (queryClient: QueryClient) =>
  ALL.filter(
    (cached) =>
      queryClient.getQueryState([
        ...cachedKeys[cached],
        'some-range'
      ])?.isInvalidated
  )

describe('what each kind of change makes stale', () => {
  it.each<
    [
      Change,
      Cached[]
    ]
  >([
    [
      'planEdit',
      [
        'plans',
        'plannedDays',
        'candidates',
        'events',
        'freezerPacks',
        'freezerMeals',
        'shoppingLists'
      ]
    ],
    [
      'freezerPack',
      [
        'plans',
        'plannedDays',
        'candidates',
        'freezerPacks'
      ]
    ],
    [
      'freezerMeal',
      [
        'plans',
        'plannedDays',
        'candidates',
        'events',
        'freezerMeals'
      ]
    ],
    [
      'recipeSaved',
      [
        'recipes',
        'ingredients',
        'freezerPacks'
      ]
    ],
    [
      'recipeDeleted',
      [
        'ingredients',
        'plans',
        'plannedDays',
        'candidates',
        'freezerPacks',
        'freezerMeals',
        'recipes',
        'shoppingLists'
      ]
    ]
  ])('%s, once it is saved or refused', async (change, stale) => {
    expect([
      ...dirtiedBy(change)
    ]).toEqual(expect.arrayContaining(stale))
    for (const outcome of [
      'saved',
      'refused'
    ]) {
      const queryClient = cachedEverything()
      await new MutationObserver(queryClient, {
        mutationFn: async () => {
          if (outcome === 'refused') throw new Error('422')
          return null
        },
        meta: {
          change
        }
      })
        .mutate()
        .catch(() => undefined)
      expect(staleIn(queryClient).sort()).toEqual(
        [
          ...stale
        ].sort()
      )
    }
  })

  it('a mutation without a kind leaves the cache alone', async () => {
    const queryClient = cachedEverything()
    await new MutationObserver(queryClient, {
      mutationFn: async () => null
    }).mutate()
    expect(staleIn(queryClient)).toEqual([])
  })
})

describe('afterQueueDrain', () => {
  it('sends the queue first, then marks the plans, the days and the stash stale (#277)', async () => {
    const queryClient = cachedEverything()
    const order: string[] = []
    vi.spyOn(queryClient, 'resumePausedMutations').mockImplementation(
      async () => {
        order.push('queue')
        expect(staleIn(queryClient)).toEqual([])
        return []
      }
    )
    await afterQueueDrain(queryClient)
    expect(order).toEqual([
      'queue'
    ])
    expect(staleIn(queryClient).sort()).toEqual(
      [
        'plans',
        'plannedDays',
        'freezerPacks',
        'freezerMeals'
      ].sort()
    )
  })
})
