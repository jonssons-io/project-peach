// Setting up a household for a scenario through the API only: what either
// adapter answers to the same requests. Modelled on the backend's
// integration tests (tests/integration/test_shopping_lists_flow.py, Kitchen).
import { expect } from 'vitest'
import { type Household, plusDays, weekdayOf } from './scenario'

export interface IngredientSpec {
  fresh?: boolean
  freezerMode?: 'wholePack' | 'loose'
  /** In a protein family of its own. */
  isProtein?: boolean
  baseUnit?: 'g' | 'ml' | 'pieces'
}

export interface RecipeSpec {
  servings?: number
  /** 30 minutes by default. */
  cookingMinutes?: number
  freezable?: boolean
  isSide?: boolean
  leftoverFriendly?: boolean
  /** A varied side recipe this main can be served with. */
  side?: string
  /** The main's sides as the API takes them, instead of `side`. */
  sides?: Record<string, unknown>[]
  specialTags?: string[]
}

export interface Kitchen {
  household: Household
  today: string
  ingredients: Record<string, string>
  recipes: Record<string, string>
  ingredient(name: string, spec?: IngredientSpec): Promise<string>
  recipe(
    name: string,
    lines: Record<string, number>,
    spec?: RecipeSpec
  ): Promise<string>
  /** A freezer pack of an ingredient that can be frozen. */
  pack(ingredient: string, size: number): Promise<string>
  /** A ready-made meal of a recipe in the freezer. */
  meal(recipe: string, servings: number): Promise<string>
  /**
   * The active plan, `first` to `first + days.length - 1`, with these
   * dinners (null leaves the day without one). Returns its id.
   */
  plan(days: (string | null)[], first?: string): Promise<string>
}

/**
 * A household with one store category, both shopping days on today's
 * weekday (so a plan from today has its big shop today and a weekly shop
 * every seventh day), and no gaps between proteins or recipes.
 */
export async function kitchen(household: Household): Promise<Kitchen> {
  const { today } = household
  const created = async (path: string, body: unknown) => {
    const answer = await household.send('POST', path, body)
    expect(answer.status, JSON.stringify(answer.body)).toBe(201)
    return answer.body.id as string
  }
  const settings = (await household.send('GET', '/api/v1/settings')).body
  const saved = await household.send('PUT', '/api/v1/settings', {
    ...settings,
    bigShoppingDay: weekdayOf(today),
    weeklyShoppingDay: weekdayOf(today),
    proteinGapDays: 0,
    proteinFamilyGapDays: 0,
    recipeGapDays: 0
  })
  expect(saved.status).toBe(200)
  const category = await created('/api/v1/store-categories', {
    name: 'Mat'
  })
  const ingredients: Record<string, string> = {}
  const recipes: Record<string, string> = {}
  const proteins = new Set<string>()

  const self: Kitchen = {
    household,
    today,
    ingredients,
    recipes,
    async ingredient(name, spec = {}) {
      const family = spec.isProtein
        ? await created('/api/v1/protein-families', {
            name: `${name}, familj`,
            emoji: '🥩'
          })
        : null
      ingredients[name] = await created('/api/v1/ingredients', {
        name,
        storeCategoryId: category,
        baseUnit: spec.baseUnit ?? 'g',
        fresh: spec.fresh ?? false,
        canBeFrozen: spec.freezerMode !== undefined,
        freezerMode: spec.freezerMode ?? null,
        thawDaysAhead: spec.freezerMode === undefined ? null : 1,
        isProtein: family !== null,
        proteinFamilyId: family
      })
      if (family !== null) {
        proteins.add(name)
      }
      return ingredients[name]
    },
    async recipe(name, lines, spec = {}) {
      recipes[name] = await created('/api/v1/recipes', {
        name,
        servings: spec.servings ?? 4,
        cookingMinutes: spec.cookingMinutes ?? 30,
        lines: Object.entries(lines).map(([ingredient, amount]) => ({
          ingredientId: ingredients[ingredient],
          amount
        })),
        instructions: null,
        sourceUrl: null,
        leftoverFriendly: spec.leftoverFriendly ?? false,
        freezable: spec.freezable ?? false,
        specialTags: spec.specialTags ?? [],
        mainProteinIngredientId:
          ingredients[
            Object.keys(lines).find((line) => proteins.has(line)) ?? ''
          ] ?? null,
        emoji: null,
        isSide: spec.isSide ?? false,
        sides:
          spec.sides ??
          (spec.side
            ? [
                {
                  kind: 'recipe',
                  recipeId: recipes[spec.side],
                  always: false
                }
              ]
            : [])
      })
      return recipes[name]
    },
    pack: (ingredient, size) =>
      created('/api/v1/freezer-packs', {
        ingredientId: ingredients[ingredient],
        size
      }),
    meal: (recipe, servings) =>
      created('/api/v1/freezer-meals', {
        recipeId: recipes[recipe],
        servings
      }),
    async plan(days, first = today) {
      const draft = await household.send('POST', '/api/v1/plans', {
        firstDay: first,
        lastDay: plusDays(first, days.length - 1),
        keepLaterDinners: true
      })
      expect(draft.status, JSON.stringify(draft.body)).toBe(201)
      const id = draft.body.id as string
      for (const [offset, name] of days.entries()) {
        const path = `/api/v1/plans/${id}/days/${plusDays(first, offset)}/dinner`
        const edit =
          name === null
            ? await household.send('DELETE', path)
            : await household.send('PUT', path, {
                recipeId: recipes[name]
              })
        expect(edit.status, JSON.stringify(edit.body)).toBe(200)
      }
      const confirmed = await household.send(
        'POST',
        `/api/v1/plans/${id}/confirm`
      )
      expect(confirmed.status, JSON.stringify(confirmed.body)).toBe(200)
      return confirmed.body.id as string
    }
  }
  return self
}

/** Everything on the list in the basket, then Handla klart. */
export async function shop(
  household: Household,
  list: {
    id: string
    items: {
      id: string
    }[]
  }
): Promise<void> {
  for (const item of list.items) {
    const ticked = await household.send(
      'PUT',
      `/api/v1/shopping-lists/${list.id}/items/${item.id}/status`,
      {
        status: 'inBasket'
      }
    )
    expect(ticked.status, JSON.stringify(ticked.body)).toBe(200)
  }
  const finished = await household.send(
    'POST',
    `/api/v1/shopping-lists/${list.id}/finish`
  )
  expect(finished.status, JSON.stringify(finished.body)).toBe(200)
}

/** The shopping lists as they are now. */
export async function lists(household: Household) {
  const answer = await household.send('GET', '/api/v1/shopping-lists')
  expect(answer.status).toBe(200)
  return answer.body as {
    id: string
    kind: string
    finished: boolean
    items: {
      id: string
      name: string
      amount: number
      previouslyBought: boolean
    }[]
  }[]
}

/** `{ name: amount }` of a warning's or a list's rows. */
export function amounts(
  rows: {
    name: string
    amount: number
  }[]
): Record<string, number> {
  return Object.fromEntries(
    rows.map((row) => [
      row.name,
      row.amount
    ])
  )
}
