// What a change makes stale (#326). The cached data the app reads, the
// query-key root each lives under, and, for each kind of change, the data it
// makes stale: one map instead of a list in every hook. It imports no
// feature, so the plan, freezer, recipes and shopping features all build
// their keys from here without importing each other.
//
// A mutation names its kind in `meta.change`, and the app's QueryClient marks
// that kind's data stale when the mutation settles, answered or not, also
// when the offline queue sends it after a reload (root-provider.ts). Data on
// screen is read again at once; the rest when it's next shown.
//
// Words used here are in CONTEXT.md (Plan edit, Stale).
import type { QueryClient } from '@tanstack/react-query'

/** The query-key root of each kind of cached data. Every query's key starts with one. */
export const cachedKeys = {
  /** The draft and the active plan. */
  plans: [
    'plans',
    'current'
  ],
  /** Planned days in a range, hand-added ones included. */
  plannedDays: [
    'plans',
    'days'
  ],
  /** The recipes that fit a day, a plan's or a hand-added one. */
  candidates: [
    'candidates'
  ],
  events: [
    'events'
  ],
  freezerPacks: [
    'freezer-packs'
  ],
  freezerMeals: [
    'freezer-meals'
  ],
  recipes: [
    'recipes'
  ],
  ingredients: [
    'ingredients'
  ],
  shoppingLists: [
    'shopping-lists'
  ]
} as const

export type Cached = keyof typeof cachedKeys

/** What each kind of change makes stale. */
const DIRTIES = {
  /**
   * A Plan edit changes what days eat, and the recipes that fit the days
   * around. The active plan's days hold their packs and boxes (#20, #277),
   * a dropped planned box leaves the events that reserved it (#254), an event
   * re-proposes the days it touches, and the shopping lists follow the
   * active plan (#81).
   */
  planEdit: [
    'plans',
    'plannedDays',
    'candidates',
    'events',
    'freezerPacks',
    'freezerMeals',
    'shoppingLists'
  ],
  /** The planner assigns packs to the dinners (#69). */
  freezerPack: [
    'freezerPacks',
    'plans',
    'plannedDays',
    'candidates'
  ],
  /**
   * A planned box's servings are its leftovers day's, and need-leftovers
   * events take boxes.
   */
  freezerMeal: [
    'freezerMeals',
    'plans',
    'plannedDays',
    'candidates',
    'events'
  ],
  /**
   * The ingredients and packs say when no recipe uses them, and a side when no
   * main has it (#384), so any recipe can change the others.
   */
  recipeSaved: [
    'recipes',
    'ingredients',
    'freezerPacks'
  ],
  /**
   * Days from today on that had the recipe become empty (#159), their
   * ingredients leave the shopping lists, and they give their packs and
   * boxes back; the recipe's eaten boxes go with it (#277). Its ingredients
   * and sides can become unused (#384).
   */
  recipeDeleted: [
    'recipes',
    'ingredients',
    'plans',
    'plannedDays',
    'candidates',
    'shoppingLists',
    'freezerPacks',
    'freezerMeals'
  ],
  /**
   * After the offline queue is sent: a replayed change can take other packs
   * than the cached plan showed, and the backend's pass changes them with no
   * request from us (#277).
   */
  queueDrained: [
    'plans',
    'plannedDays',
    'freezerPacks',
    'freezerMeals'
  ]
} as const satisfies Record<string, readonly Cached[]>

export type Change = keyof typeof DIRTIES

declare module '@tanstack/react-query' {
  interface Register {
    mutationMeta: {
      /** The kind of change: the app's QueryClient marks its data stale when it settles. */
      change?: Change
    }
  }
}

/** The data a kind of change makes stale. */
export function dirtiedBy(change: Change): readonly Cached[] {
  return DIRTIES[change]
}

/** Marks the data `change` makes stale; settles once what's on screen has been read again. */
export async function markStale(
  queryClient: QueryClient,
  change: Change
): Promise<void> {
  await Promise.all(
    DIRTIES[change].map((cached) =>
      queryClient.invalidateQueries({
        queryKey: cachedKeys[cached]
      })
    )
  )
}

/** Sends the changes waiting offline, then marks what they and the backend's pass changed stale. */
export async function afterQueueDrain(queryClient: QueryClient): Promise<void> {
  await queryClient.resumePausedMutations()
  await markStale(queryClient, 'queueDrained')
}
