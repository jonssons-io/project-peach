// An in-memory stand-in for the shopping list endpoints, loaded only when
// VITE_MOCK_API=true (see src/api/mocks.ts). The backend serves the six
// operations of the contract (#76) and the extra items (#78); the mock follows
// its rules (#286, #294), including the changes after shopping (#80) and the
// shared basket (#167, #311). Lists live for the page's lifetime and
// reset on reload.
//
// The lists are built the first time they're asked for after a plan is
// confirmed, by a simple stand-in for the backend's rules (#25):
// - The big list is on the last big shopping day on or before the plan's
//   first day, or today if that has passed. It has the fresh goods for the
//   dinners up to the first weekly shopping day after it, and every dry and
//   frozen good (not `fresh`) for the whole plan.
// - Each weekly shopping day after that, within the plan, gets a list of the
//   fresh goods for the dinners up to the next one.
// - The same ingredient is added up, scaled to each dinner's servings.
// Changes follow the rules in ops.ts. Lists are never removed.
// - Each side's ingredients are added for its dinner, scaled with the main
//   (#73, #338). An ingredient side saved before sides had amounts is one row
//   per ingredient with `amount: null`, never added into a sum (#289).
// - Dinners added by hand outside the plan, or with no plan at all, get a
//   list of their own for each shopping week, with `planId: null`, dry
//   goods too (#289).
// - What a dinner takes from the freezer (`PlanDinner.packs`) is taken off
//   its ingredients (#277), and amounts are rounded to four decimals.
//
// Shopping together (#168): whoever sets a status on a list is one of its
// shoppers until they press Handla klart, and the basket is bought when the
// last one does (or with "för alla"). To try it on one phone, a pretend
// member, Anna, joins a list a few seconds after you put the first thing in
// its basket: she puts one more item in it and keeps shopping until someone
// presses Handla klart för alla.
//
// When the plan changes, the lists are built again and matched to the ones
// in use by the contract's "After shopping" rules (#80, mock-rebuild.ts), and
// `sync()` says what the change left of the shopping: the `unusedBought` that
// src/api/mocks.ts puts in the answer to the change. Clearing the plan takes
// its lists away, so everything bought for its dinners from today on is left
// over.
import { MEMBER_ANNA, MEMBER_YOU, stableId } from '@/api/mock-ids'
import type { Ingredient } from '@/features/ingredients/api'
import type { Plan } from '@/features/plan/api'
import { addDays, today, weekdayIndex } from '@/features/plan/dates'
import { dayKind } from '@/features/plan/day-kind'
import type { UnusedBought } from '@/features/plan/unused-bought'
import type { Recipe } from '@/features/recipes/api'
import { scaleAmount } from '@/features/recipes/scale'
import { sideLines } from '@/features/recipes/sides'
import { readMockSettings } from '@/features/settings/mock-api'
import {
  type HouseholdSettings,
  WEEKDAYS,
  type Weekday
} from '@/features/settings/settings'
import { t } from '@/lib/i18n'
import type {
  ExtraItemInput,
  Shopper,
  ShoppingItem,
  ShoppingItemStatus,
  ShoppingList,
  ShoppingListKind,
  ShoppingOp
} from './api'
import {
  type Ledger,
  newLedger,
  newlyAdded,
  rebuildLists,
  recordOp
} from './mock-rebuild'
import { applyOp, completesShop, withShopper } from './ops'

/** The last `weekday` on or before `day`. */
export function lastWeekdayOnOrBefore(day: string, weekday: Weekday): string {
  const back = (weekdayIndex(day) - WEEKDAYS.indexOf(weekday) + 7) % 7
  return addDays(day, -back)
}

/** The first `weekday` after `day`. */
export function nextWeekdayAfter(day: string, weekday: Weekday): string {
  const ahead = (WEEKDAYS.indexOf(weekday) - weekdayIndex(day) + 7) % 7 || 7
  return addDays(day, ahead)
}

type PlanDay = Plan['days'][number]

type BuildOptions = {
  /** The active plan; null when there is none (#289). */
  plan: Plan | null
  /**
   * Dinners added by hand to days the plan doesn't cover (#289). They get
   * lists of their own with no plan, dry goods too.
   */
  handDays?: PlanDay[]
  recipes: Recipe[]
  ingredients: Ingredient[]
  settings: HouseholdSettings
  today: string
}

/**
 * The shopping lists, one per shopping day in order, everything to buy. A
 * day of the plan with nothing to buy gets an empty list; a list for
 * hand-added dinners outside the plan exists only when needed (#289).
 */
export function buildShoppingLists({
  plan,
  handDays = [],
  recipes,
  ingredients,
  settings,
  today: todayDay
}: BuildOptions): ShoppingList[] {
  const recipeById = new Map(
    recipes.map((recipe) => [
      recipe.id,
      recipe
    ])
  )
  const ingredientById = new Map(
    ingredients.map((ingredient) => [
      ingredient.id,
      ingredient
    ])
  )

  /**
   * Each ingredient's amount for the dinners of `days` in the period, and
   * the ingredients served as a plain side without an amount.
   */
  function needs(days: PlanDay[], firstDay: string, lastDay: string) {
    const amounts = new Map<string, number>()
    const plain = new Set<string>()
    for (const day of days) {
      if (day.date < firstDay || day.date > lastDay || !day.dinner) continue
      // Leftovers are bought on their cooking day, and freezer meals not at
      // all (#61). Only a cooking day is bought for; the day's events can't
      // make it one, since a day they decide cooks nothing (#315).
      if (dayKind(day.dinner, []) !== 'cooking') continue
      const { recipeId, servings, sides, packs } = day.dinner
      const recipe = recipeId ? recipeById.get(recipeId) : undefined
      if (!recipe) continue
      const lines = [
        ...recipe.lines.map((line) => ({
          ingredientId: line.ingredientId,
          amount: scaleAmount(line.amount, recipe.servings, servings)
        })),
        ...sides.flatMap((side) => sideLines(side, recipe, servings, recipes))
      ]
      const dinner = new Map<string, number>()
      for (const { ingredientId, amount } of lines) {
        if (amount === null) plain.add(ingredientId)
        else dinner.set(ingredientId, (dinner.get(ingredientId) ?? 0) + amount)
      }
      for (const [ingredientId, amount] of dinner) {
        // Per dinner: what is over of a big pack covers no other day's need.
        const covered = packs
          .filter((pack) => pack.ingredientId === ingredientId)
          .reduce((sum, pack) => sum + pack.amount, 0)
        if (amount > covered) {
          amounts.set(
            ingredientId,
            (amounts.get(ingredientId) ?? 0) + amount - covered
          )
        }
      }
    }
    return {
      amounts: new Map(
        [
          ...amounts
        ]
          .map(
            ([id, amount]) =>
              [
                id,
                Math.round(amount * 10_000) / 10_000
              ] as const
          )
          .filter(([, amount]) => amount > 0)
      ),
      plain
    }
  }
  type Needs = ReturnType<typeof needs>

  function list(
    kind: ShoppingListKind,
    id: string,
    planId: string | null,
    shoppingDay: string,
    firstDay: string,
    lastDay: string,
    { amounts, plain }: Needs
  ): ShoppingList {
    const items: ShoppingItem[] = []
    const known = (ingredientId: string) => {
      const ingredient = ingredientById.get(ingredientId)
      return {
        name: ingredient?.name ?? t('shopping.unknownIngredient'),
        storeCategoryId: ingredient?.storeCategoryId ?? null
      }
    }
    for (const [ingredientId, amount] of amounts) {
      const ingredient = ingredientById.get(ingredientId)
      items.push({
        id: stableId(`${id}-${ingredientId}`),
        ingredientId,
        ...known(ingredientId),
        amount,
        unit: ingredient?.baseUnit ?? null,
        status: 'toBuy',
        atHomeAmount: null,
        previouslyBought: false
      })
    }
    // A plain side without an amount: one row, never added to a sum.
    for (const ingredientId of plain) {
      items.push({
        id: plainRowId(id, ingredientId),
        ingredientId,
        ...known(ingredientId),
        amount: null,
        unit: null,
        status: 'toBuy',
        atHomeAmount: null,
        previouslyBought: false
      })
    }
    return {
      id,
      planId,
      kind,
      shoppingDay,
      firstDay,
      lastDay,
      items,
      finished: false,
      stillShopping: []
    }
  }

  const isFresh = (ingredientId: string) =>
    ingredientById.get(ingredientId)?.fresh ?? true
  const only = ({ amounts, plain }: Needs, fresh: boolean): Needs => ({
    amounts: new Map(
      [
        ...amounts
      ].filter(([ingredientId]) => isFresh(ingredientId) === fresh)
    ),
    plain: new Set(
      [
        ...plain
      ].filter((ingredientId) => isFresh(ingredientId) === fresh)
    )
  })
  const merge = (a: Needs, b: Needs): Needs => ({
    amounts: new Map([
      ...a.amounts,
      ...b.amounts
    ]),
    plain: new Set([
      ...a.plain,
      ...b.plain
    ])
  })

  const lists: ShoppingList[] = []
  if (plan) {
    const plannedBig = lastWeekdayOnOrBefore(
      plan.firstDay,
      settings.bigShoppingDay
    )
    const bigDay = plannedBig < todayDay ? todayDay : plannedBig

    const weeklyDays: string[] = []
    for (
      let day = nextWeekdayAfter(bigDay, settings.weeklyShoppingDay);
      day <= plan.lastDay;
      day = addDays(day, 7)
    ) {
      if (day > plan.firstDay) weeklyDays.push(day)
    }
    const planNeeds = (firstDay: string, lastDay: string) =>
      needs(plan.days, firstDay, lastDay)
    const weekOneLast = weeklyDays[0]
      ? addDays(weeklyDays[0], -1)
      : plan.lastDay
    lists.push(
      list(
        'big',
        stableId(`${plan.id}-list-0`),
        plan.id,
        bigDay,
        plan.firstDay,
        plan.lastDay,
        merge(
          only(planNeeds(plan.firstDay, weekOneLast), true),
          only(planNeeds(plan.firstDay, plan.lastDay), false)
        )
      )
    )
    weeklyDays.forEach((day, i) => {
      const last = weeklyDays[i + 1]
        ? addDays(weeklyDays[i + 1], -1)
        : plan.lastDay
      lists.push(
        list(
          'perishables',
          stableId(`${plan.id}-list-${i + 1}`),
          plan.id,
          day,
          day,
          last,
          only(planNeeds(day, last), true)
        )
      )
    })
  }

  // Hand-added dinners outside the plan: one list for each shopping week
  // that has a dinner needing something, with no plan, dry goods too (#289).
  const outside = handDays.filter(
    (day) =>
      day.date >= todayDay &&
      (!plan || day.date < plan.firstDay || day.date > plan.lastDay)
  )
  const weeks = new Set(
    outside.map((day) =>
      lastWeekdayOnOrBefore(day.date, settings.weeklyShoppingDay)
    )
  )
  for (const shoppingDay of [
    ...weeks
  ].sort()) {
    const last = addDays(shoppingDay, 6)
    const week = needs(outside, shoppingDay, last)
    if (week.amounts.size === 0 && week.plain.size === 0) continue
    lists.push(
      list(
        'perishables',
        stableId(`hand-list-${shoppingDay}`),
        null,
        shoppingDay,
        shoppingDay,
        last,
        week
      )
    )
  }
  // The big list is always first, the rest in shopping-day order.
  return lists.sort((a, b) =>
    a.kind === b.kind
      ? a.shoppingDay.localeCompare(b.shoppingDay)
      : a.kind === 'big'
        ? -1
        : 1
  )
}

type ShoppingMockOptions = {
  /** The household's active plan, as the plan mock has it now. */
  activePlan: () => Promise<Plan | null>
  /**
   * The dinners added by hand from today on (#289): they have lists with no
   * plan, also when no plan is active.
   */
  handDays?: () => Promise<PlanDay[]>
  recipes: () => Recipe[]
  ingredients: () => Ingredient[]
  settings?: () => HouseholdSettings
  /** Who is calling: the signed-in member (#168). */
  caller?: () => Shopper
  /**
   * The pretend member who joins a list's shop (#168), and how long after
   * your first tick into its basket; null for nobody.
   */
  companion?: {
    shopper: Shopper
    delayMs: number
  } | null
}

/** The pretend member who shops with you in the mock (#168). */
export const MOCK_ANNA: Shopper = {
  memberId: MEMBER_ANNA,
  name: 'Anna'
}

const YOU: Shopper = {
  memberId: MEMBER_YOU,
  name: 'Du'
}

function problem(status: number, title: string, detail: string, code?: string) {
  return Response.json(
    {
      status,
      title,
      detail,
      ...(code
        ? {
            code
          }
        : {})
    },
    {
      status,
      headers: {
        'Content-Type': 'application/problem+json'
      }
    }
  )
}

function notFound(detail: string) {
  return problem(404, 'Not Found', detail)
}

const ITEMS = /^\/api\/v1\/shopping-lists\/([^/]+)\/items$/
const ITEM = /^\/api\/v1\/shopping-lists\/([^/]+)\/items\/([^/]+)$/

/**
 * Answers the shopping list requests from memory. Returns undefined for any
 * other request, so the caller can pass it on.
 */
export function createShoppingMockHandler({
  activePlan,
  handDays = async () => [],
  recipes,
  ingredients,
  settings = readMockSettings,
  caller = () => YOU,
  companion = {
    shopper: MOCK_ANNA,
    delayMs: 4_000
  }
}: ShoppingMockOptions) {
  /**
   * The lists the companion has joined (or is about to) since they were last
   * finished, with the timer for joining.
   */
  const joined = new Map<string, ReturnType<typeof setTimeout>>()
  let current: {
    plan: Plan | null
    /** The plan's and the hand-added dinners, to tell when they change. */
    signature: string
    /** Those dinners' days, to tell which a change dropped or moved. */
    days: DinnerDay[]
    lists: ShoppingList[]
    ledger: Ledger
    /** Bought and unused, per ingredient, as of the last change. */
    unused: Map<string, number>
    /** Bought fresh goods needed later, as of the last change. */
    mayGoStale: Map<string, number>
  } | null = null

  const build = (plan: Plan | null, hand: PlanDay[]) =>
    buildShoppingLists({
      plan,
      handDays: hand,
      recipes: recipes(),
      ingredients: ingredients(),
      settings: settings(),
      today: today()
    })

  /**
   * Brings the lists up to date with the active plan. After a change to its
   * dinners, says what bought ingredients the change left unused (#81).
   */
  async function sync(): Promise<UnusedBought | null> {
    const plan = await activePlan()
    const hand = await handDays()
    const target = build(plan, hand)
    const gone = !plan && target.length === 0
    if (!current && gone) return null
    const signature = dinnersOf(plan, hand)
    // The planned days (hand) include the plan's own: one per date.
    const days: DinnerDay[] = [
      ...new Map(
        [
          ...(plan?.days ?? []),
          ...hand
        ].map((day) => [
          day.date,
          day
        ])
      ).values()
    ]
    if (!current || (plan && current.plan?.id !== plan.id)) {
      current = {
        plan,
        signature,
        days,
        lists: target,
        ledger: newLedger(),
        unused: new Map(),
        mayGoStale: new Map()
      }
      return null
    }
    if (current.signature === signature) return null
    const ingredientById = new Map(
      ingredients().map((ingredient) => [
        ingredient.id,
        ingredient
      ])
    )
    const rebuilt = rebuildLists({
      lists: current.lists,
      target,
      ledger: current.ledger,
      today: today(),
      isFresh: (id) => ingredientById.get(id)?.fresh ?? true
    })
    const meta = (id: string) => {
      const ingredient = ingredientById.get(id)
      return (
        ingredient && {
          name: ingredient.name,
          unit: ingredient.baseUnit,
          storeCategoryId: ingredient.storeCategoryId
        }
      )
    }
    const items = newlyAdded(current.unused, rebuilt.unused, meta)
    const mayGoStale = newlyAdded(current.mayGoStale, rebuilt.mayGoStale, meta)
    // The hand-added dinners count as much as the plan's (#289): taking one
    // away after shopping leaves what was bought for it over.
    const before = current.days
    // The lists go with a cleared plan; what was bought for it is left over.
    current = gone
      ? null
      : {
          ...current,
          plan,
          signature,
          days,
          lists: withPlainRows(rebuilt.lists, target),
          unused: rebuilt.unused,
          mayGoStale: rebuilt.mayGoStale
        }
    if (items.length === 0 && mayGoStale.length === 0) return null
    const changed = changedDinners(before, days)
    const using = (
      ingredients: {
        ingredientId: string
      }[]
    ) => {
      const ids = new Set(ingredients.map((item) => item.ingredientId))
      return (dinner: { recipeId: string }) =>
        recipes()
          .find((recipe) => recipe.id === dinner.recipeId)
          ?.lines.some((line) => ids.has(line.ingredientId)) ?? false
    }
    return {
      droppedDinners: changed.dropped.filter(using(items)),
      items,
      movedDinners: changed.moved.filter(using(mayGoStale)),
      mayGoStale
    }
  }

  async function lists(): Promise<ShoppingList[]> {
    await sync()
    return current?.lists ?? []
  }

  /** Applies a change, noting what it bought or found at home first. */
  function apply(before: ShoppingList[], op: ShoppingOp): ShoppingList[] {
    if (current) recordOp(current.ledger, before, op)
    return applyOp(before, op)
  }

  const ROUTES: [
    RegExp,
    string,
    ShoppingOp['type']
  ][] = [
    [
      /^\/api\/v1\/shopping-lists\/([^/]+)\/items\/([^/]+)\/status$/,
      'PUT',
      'status'
    ],
    [
      /^\/api\/v1\/shopping-lists\/([^/]+)\/items\/([^/]+)\/move$/,
      'POST',
      'move'
    ],
    [
      /^\/api\/v1\/shopping-lists\/([^/]+)\/items\/([^/]+)\/at-home$/,
      'PUT',
      'atHome'
    ],
    [
      /^\/api\/v1\/shopping-lists\/([^/]+)\/finish$/,
      'POST',
      'finish'
    ]
  ]

  /**
   * After your first tick into a list's basket, the companion joins the
   * shop: puts one more item in the basket and keeps shopping.
   */
  function joinLater(listId: string) {
    if (!companion || joined.has(listId)) return
    const timer = setTimeout(() => {
      const list = current?.lists.find((candidate) => candidate.id === listId)
      const item = list?.items.find((candidate) => candidate.status === 'toBuy')
      if (!current || !list || !item) {
        joined.delete(listId)
        return
      }
      current.lists = shopping(
        apply(current.lists, {
          type: 'status',
          listId,
          itemId: item.id,
          status: 'inBasket'
        }),
        listId,
        companion.shopper
      )
    }, companion.delayMs)
    joined.set(listId, timer)
  }

  const handle = async (request: Request): Promise<Response | undefined> => {
    const { pathname } = new URL(request.url)
    const method = request.method.toUpperCase()

    if (pathname === '/api/v1/shopping-lists' && method === 'GET') {
      return Response.json(await lists())
    }
    if (
      pathname === '/api/v1/shopping-lists/confirm-inventory' &&
      method === 'POST'
    ) {
      const updated = apply(await lists(), {
        type: 'confirmInventory'
      })
      if (current) current.lists = updated
      return Response.json(updated)
    }

    // Extra items (#78): add one, or remove it.
    const addTo = method === 'POST' ? pathname.match(ITEMS) : null
    const removeFrom = method === 'DELETE' ? pathname.match(ITEM) : null
    if (addTo || removeFrom) {
      const [, listId, itemId] = (addTo ?? removeFrom ?? []).map((part) =>
        decodeURIComponent(part)
      )
      const before = await lists()
      const list = before.find((candidate) => candidate.id === listId)
      if (!list) return notFound('No shopping list with that id.')
      if (addTo) {
        const input = (await request.json()) as ExtraItemInput
        if (!input.id || !input.name?.trim()) {
          return problem(400, 'Bad Request', 'An item needs an id and a name.')
        }
        // A replayed id answers 200 with the stored item, wherever it is.
        const existing = before
          .flatMap((candidate) => candidate.items)
          .find((item) => item.id === input.id)
        if (existing) return Response.json(existing)
        const updated = apply(before, {
          type: 'add',
          listId,
          item: input
        })
        if (current) current.lists = updated
        return Response.json(
          updated
            .find((candidate) => candidate.id === listId)
            ?.items.find((item) => item.id === input.id),
          {
            status: 201
          }
        )
      }
      const item = list.items.find((candidate) => candidate.id === itemId)
      if (!item) return notFound('No shopping list item with that id.')
      if (item.ingredientId !== null) {
        return problem(
          409,
          'Conflict',
          'Only free-text items can be removed.',
          'notExtraItem'
        )
      }
      const updated = apply(before, {
        type: 'remove',
        listId,
        itemId
      })
      if (current) current.lists = updated
      return new Response(null, {
        status: 204
      })
    }

    const route = ROUTES.find(
      ([pattern, routeMethod]) =>
        routeMethod === method && pattern.test(pathname)
    )
    if (!route) return undefined
    const [pattern, , type] = route
    const [, listId, itemId] = (pathname.match(pattern) ?? []).map((part) =>
      decodeURIComponent(part)
    )
    const before = await lists()
    const list = before.find((candidate) => candidate.id === listId)
    if (!list) return notFound('No shopping list with that id.')
    if (itemId && !list.items.some((item) => item.id === itemId)) {
      return notFound('No shopping list item with that id.')
    }
    if (type === 'finish') {
      // No body at all is what finish did before the shared basket: what is
      // in the basket is settled, and every shopper is done.
      const text = await request.text()
      const body = text.trim() === '' ? undefined : parseFinishBody(text)
      if (body === null) {
        return problem(
          422,
          'Unprocessable Content',
          'The body must be {inBasket: string[], forEveryone: boolean}.'
        )
      }
      const op: ShoppingOp = {
        type: 'finish',
        listId,
        // Ids no longer on the list are ignored.
        inBasket: body?.inBasket ?? [],
        forEveryone: body ? body.forEveryone === true : true,
        by: caller().memberId
      }
      const settled = completesShop(list, op)
      // Sending it again changes nothing: what was settled is gone.
      const updated = apply(before, op)
      if (current) current.lists = updated
      if (settled) {
        clearTimeout(joined.get(listId))
        joined.delete(listId)
      }
      return Response.json(updated.find((candidate) => candidate.id === listId))
    }
    const body = (await request.json()) as {
      status?: ShoppingItemStatus
      toListId?: string
      amount?: number | null
    }
    if (type === 'move') {
      if (!before.some((c) => c.id === body.toListId)) {
        return notFound('No shopping list to move to with that id.')
      }
      if (body.toListId === listId) {
        return problem(
          422,
          'Unprocessable Content',
          "An item can't be moved to the list it is on.",
          'moveToSameList'
        )
      }
    }
    if (type === 'atHome') {
      const item = list.items.find((candidate) => candidate.id === itemId)
      const amount = body.amount ?? null
      if (amount !== null && amount < 0) {
        return problem(
          422,
          'Unprocessable Content',
          "The amount at home can't be below 0."
        )
      }
      if (amount !== null && amount > 0 && item?.amount === null) {
        return problem(
          422,
          'Unprocessable Content',
          "An item with no amount can't have an amount at home.",
          'atHomeNotApplicable'
        )
      }
      if (amount !== null && item?.amount != null && amount > item.amount) {
        return problem(
          422,
          'Unprocessable Content',
          "The amount at home is more than the item's amount.",
          'atHomeTooLarge'
        )
      }
    }
    const op = {
      type,
      listId,
      itemId,
      status: body.status,
      toListId: body.toListId,
      amount: body.amount ?? null
    } as ShoppingOp
    let updated = apply(before, op)
    if (type === 'status') {
      // Only what is done while shopping makes the caller one of the list's
      // shoppers. Inventory work (haveAtHome, toBuy) neither adds them nor
      // changes whether they are shopping.
      if (body.status === 'inBasket' || body.status === 'nextTime') {
        updated = shopping(updated, listId, caller())
      }
      if (body.status === 'inBasket') joinLater(listId)
    }
    if (current) current.lists = updated

    const after = updated.find((candidate) => candidate.id === listId)
    if (type === 'status' || type === 'atHome') {
      return Response.json(after?.items.find((item) => item.id === itemId))
    }
    if (type === 'move') {
      return Response.json(
        updated.find((candidate) => candidate.id === body.toListId)
      )
    }
    return Response.json(after)
  }

  return Object.assign(handle, {
    sync
  })
}

/**
 * A finish body, or null when it isn't one: `inBasket` is a list of ids and
 * `forEveryone` a boolean, both optional.
 */
function parseFinishBody(text: string): {
  inBasket?: string[]
  forEveryone?: boolean
} | null {
  let body: unknown
  try {
    body = JSON.parse(text)
  } catch {
    return null
  }
  if (typeof body !== 'object' || body === null || Array.isArray(body)) {
    return null
  }
  const { inBasket, forEveryone } = body as Record<string, unknown>
  if (
    inBasket !== undefined &&
    !(Array.isArray(inBasket) && inBasket.every((id) => typeof id === 'string'))
  ) {
    return null
  }
  if (forEveryone !== undefined && typeof forEveryone !== 'boolean') {
    return null
  }
  return body as {
    inBasket?: string[]
    forEveryone?: boolean
  }
}

/** The lists with `shopper` shopping one of them. */
function shopping(
  lists: ShoppingList[],
  listId: string,
  shopper: Shopper
): ShoppingList[] {
  return lists.map((list) =>
    list.id === listId ? withShopper(list, shopper) : list
  )
}

/** The ids of the plain-ingredient rows (#289) the mock has built. */
const plainRowIds = new Set<string>()

function plainRowId(listId: string, ingredientId: string): string {
  const id = stableId(`${listId}-${ingredientId}-plain`)
  plainRowIds.add(id)
  return id
}

/**
 * Sets the plain-ingredient rows (no amount, #289) of each list to the
 * target's, keeping the status of a row that is still there. The rebuild
 * rules in mock-rebuild.ts work on amounts and leave these rows alone.
 */
function withPlainRows(
  lists: ShoppingList[],
  target: ShoppingList[]
): ShoppingList[] {
  const isPlain = (item: ShoppingItem) => plainRowIds.has(item.id)
  return lists.map((list) => {
    const built = target.find((candidate) => candidate.id === list.id)
    if (!built) return list
    const before = new Map(
      list.items.filter(isPlain).map((item) => [
        item.id,
        item
      ])
    )
    const plain = built.items
      .filter(isPlain)
      .map((item) => before.get(item.id) ?? item)
    if (plain.length === 0 && before.size === 0) return list
    return {
      ...list,
      finished: plain.some((item) => !before.has(item.id))
        ? false
        : list.finished,
      items: [
        ...list.items.filter((item) => !isPlain(item)),
        ...plain
      ]
    }
  })
}

/** The dinners, for telling when they've changed. */
/** A day with its dinner: the active plan's, or one added by hand. */
type DinnerDay = Pick<PlanDay, 'date' | 'dinner'>

function dinnersOf(plan: Plan | null, hand: PlanDay[]): string {
  return JSON.stringify(
    [
      ...(plan?.days ?? []),
      ...hand
    ].map((day) => [
      day.date,
      day.dinner?.recipeId,
      day.dinner?.servings,
      day.dinner?.leftoversOf,
      day.dinner?.fromFreezer.length,
      // The sides' ingredients are on the lists too (#73).
      day.dinner?.sides ?? []
    ])
  )
}

/**
 * The dinners from today on that `before` cooked and `after` doesn't cook
 * that day: moved, when `after` cooks the recipe on a day `before` didn't,
 * otherwise dropped.
 */
function changedDinners(
  before: DinnerDay[],
  after: DinnerDay[]
): {
  dropped: UnusedBought['droppedDinners']
  moved: UnusedBought['movedDinners']
} {
  const cooked = (days: DinnerDay[], date: string) => {
    const dinner = days.find((day) => day.date === date)?.dinner
    return dinner && !dinner.leftoversOf && dinner.fromFreezer.length === 0
      ? dinner.recipeId
      : undefined
  }
  const dropped: UnusedBought['droppedDinners'] = []
  const moved: UnusedBought['movedDinners'] = []
  for (const day of before) {
    const recipeId = cooked(before, day.date)
    if (!recipeId || day.date < today()) continue
    if (cooked(after, day.date) === recipeId) continue
    const to = after.find(
      (other) =>
        other.date !== day.date &&
        cooked(after, other.date) === recipeId &&
        cooked(before, other.date) !== recipeId
    )
    if (to) {
      moved.push({
        recipeId,
        from: day.date,
        to: to.date
      })
    } else {
      dropped.push({
        date: day.date,
        recipeId
      })
    }
  }
  return {
    dropped,
    moved
  }
}
