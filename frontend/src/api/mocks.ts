import { client } from '@/api/generated/client.gen'
import type { UnusedBought } from '@/api/generated/types.gen'
import { MEMBER_YOU } from '@/api/mock-ids'
import { addDays, today as todayDay } from '@/features/plan/dates'

/** True when VITE_MOCK_API=true: endpoints the backend lacks are faked in memory. */
export const MOCK_API = import.meta.env.VITE_MOCK_API === 'true'

/** Who the mock takes the caller to be (the shopper on a list, #168). */
export interface MockCaller {
  memberId: string
  name: string
}

export interface MockApiOptions {
  /** The signed-in member. Defaults to "Du" (`MEMBER_YOU`). */
  caller?: () => MockCaller
  /**
   * `demo` (the default): each feature's small seed plus the demo data, so a
   * plan fills up. `empty`: nothing, like a new household on the backend.
   */
  seed?: 'demo' | 'empty'
  /**
   * A pretend member, Anna, who joins a list a few seconds after your first
   * tick (#168). On by default; off where only the contract's behaviour
   * should show.
   */
  companion?: boolean
}

/**
 * The in-memory backend: the contract's second adapter (#310). Answers a
 * request the way the backend would, or undefined for a request it doesn't
 * know, which the caller passes on. Each call starts a separate household,
 * seeded as `seed` says.
 *
 * It does what the backend does around the handlers, too: a change that
 * answers with an `unusedBought` field (the plan and event mocks answer
 * null) gets what the shopping mock worked out that the change left over
 * (#80). It does not push or wait: `onShoppingChanged` is told about every
 * saved change to the shopping lists, and the caller decides what to do.
 */
export async function createMockApi(
  options: MockApiOptions & {
    onShoppingChanged?: () => void
  } = {}
): Promise<(request: Request) => Promise<Response | undefined>> {
  const caller =
    options.caller ??
    (() => ({
      memberId: MEMBER_YOU,
      name: 'Du'
    }))
  const [
    { createMockHandler, seedData },
    { createFreezerMockHandler, seedPacks },
    { createFreezerMealMockHandler, seedMeals },
    { createRecipeMockHandler, seedRecipes },
    { createPlanMockHandler },
    { createEventMockHandler },
    { createShoppingMockHandler },
    { createUsualItemMockHandler },
    demo,
    { createCalendarMockHandler },
    { createSettingsMockHandler },
    { createFreezerRemindersMockHandler },
    { withUnused }
  ] = await Promise.all([
    import('@/features/ingredients/mock-api'),
    import('@/features/freezer/mock-api'),
    import('@/features/freezer/meals-mock-api'),
    import('@/features/recipes/mock-api'),
    import('@/features/plan/mock-api'),
    import('@/features/plan/events-mock-api'),
    import('@/features/shopping/mock-api'),
    import('@/features/shopping/usual-mock-api'),
    import('./demo-data'),
    import('@/features/calendar/mock-api'),
    import('@/features/settings/mock-api'),
    import('@/features/push/mock-api'),
    import('@/features/recipes/unused-mock')
  ])
  const seeded = (options.seed ?? 'demo') === 'demo'
  // Each feature's small seed, plus the demo data so a plan fills up.
  const ingredientData = seeded
    ? seedData()
    : {
        storeCategories: [],
        proteinFamilies: [],
        ingredients: []
      }
  if (seeded) {
    ingredientData.storeCategories.push(...demo.demoStoreCategories)
    // The store order starts A–Ö, as the backend's does (#169).
    ingredientData.storeCategories.sort((a, b) =>
      a.name.localeCompare(b.name, 'sv')
    )
    ingredientData.proteinFamilies.push(...demo.demoProteinFamilies)
    ingredientData.ingredients.push(...demo.demoIngredients)
  }
  const recipes = seeded
    ? [
        ...seedRecipes(),
        ...demo.demoRecipes
      ]
    : []
  const packs = seeded
    ? [
        ...seedPacks(),
        ...demo.demoPacks()
      ]
    : []
  // Like the real API, an ingredient a recipe or a freezer pack uses can't
  // be removed (409).
  const ingredientInUse = (id: string) =>
    packs.some((p) => p.ingredientId === id) ||
    recipes.some(
      (r) =>
        r.mainProteinIngredientId === id ||
        r.lines.some((l) => l.ingredientId === id) ||
        r.sides.some((s) => s.kind === 'ingredient' && s.ingredientId === id)
    )
  // The planner reads the events and the freezer's meals, and a change to
  // either changes the days it touches. Events reserve freezer meals.
  // The ingredients give each recipe's main protein, for the gaps.
  const planHandler = createPlanMockHandler({
    recipes: () => recipes,
    ingredients: () => ingredientData.ingredients,
    // Packs are assigned to the dinners from the freezer's stock (#69).
    packs: () => packs,
    events: () => events.events(),
    meals: () => meals.meals(),
    // A dropped planned box leaves the events that reserved it (#254).
    onBoxesDropped: (ids) => events.dropMeals(ids)
  })
  const events = createEventMockHandler({
    recipes: () => recipes,
    meals: () => meals.meals(),
    onChange: (dates, before) => planHandler.followEvents(dates, before)
  })
  // Ready-made meals check against the recipes' current list.
  const meals = createFreezerMealMockHandler(
    () => recipes,
    seeded
      ? [
          ...seedMeals(),
          ...demo.demoMeals()
        ]
      : [],
    {
      // Reserved by an event, or by a day the planner made (#240).
      plannedFor: (mealId) =>
        events.plannedFor(mealId) ?? planHandler.plannedBy(mealId),
      // The boxes the plans will freeze (#71).
      planned: () => planHandler.plannedMeals(),
      // Taken out of the list while a day of the active plan from today on
      // holds them (#20), an event's day in the plan too. A meal an event
      // reserves outside the plan is listed, with plannedFor (#310).
      held: (mealId) => planHandler.holdsMeal(mealId)
    }
  )
  // The shopping lists are built from the active plan when first asked for,
  // and follow its changes (#81).
  const shopping = createShoppingMockHandler({
    ...(options.companion === false && {
      companion: null
    }),
    activePlan: async () => {
      const response = await planHandler(
        new Request('http://mock/api/v1/plans/current')
      )
      return response ? (await response.json()).active : null
    },
    // The hand-added dinners have lists too, with or without a plan (#289).
    handDays: async () => {
      const from = todayDay()
      const response = await planHandler(
        new Request(
          `http://mock/api/v1/plans/days?from=${from}&to=${addDays(from, 99)}`
        )
      )
      return response ? await response.json() : []
    },
    recipes: () => recipes,
    ingredients: () => ingredientData.ingredients,
    // A pack put in the freezer uses up what was bought (#395).
    packs: () => packs,
    // The signed-in member shops (#168).
    caller
  })
  const handlers = [
    createMockHandler(ingredientData, {
      inUse: ingredientInUse,
      usage: (id) => ({
        recipeLines: recipes.filter(
          (r) =>
            r.lines.some((l) => l.ingredientId === id) ||
            r.sides.some(
              (s) =>
                s.kind === 'ingredient' &&
                s.ingredientId === id &&
                s.amount !== null
            )
        ).length,
        packs: packs.filter((p) => p.ingredientId === id).length
      })
    }),
    // The freezer checks packs against the ingredients' current list.
    createFreezerMockHandler(
      () => ingredientData.ingredients,
      packs,
      // What the active plan holds is taken out of the list (#20).
      () => planHandler.heldPacks()
    ),
    // Recipes check their main protein against the ingredients' list. Like
    // the real API, a recipe with ready-made meals in the freezer can't be
    // removed (409).
    createRecipeMockHandler(recipes, () => ingredientData.ingredients, {
      inUse: (id) => meals.meals().some((meal) => meal.recipeId === id)
    }),
    meals,
    // The planner picks from the recipe bank as it is now.
    planHandler,
    events,
    shopping,
    createUsualItemMockHandler(seeded ? undefined : [], () =>
      ingredientData.storeCategories.map((category) => category.id)
    ),
    createCalendarMockHandler(),
    createSettingsMockHandler(),
    createFreezerRemindersMockHandler()
  ]
  return async (request) => {
    const method = request.method.toUpperCase()
    const change = method !== 'GET'
    // The lists catch up with the plan as it was, so the answer names only
    // what this change left unused. Nothing to catch up on is a no-op.
    if (change) await shopping.sync()
    for (const handle of handlers) {
      const handled = await handle(request.clone())
      if (!handled) continue
      const mocked = await withUnused(request, handled, recipes)
      if (!change || !mocked.ok) return mocked
      const answer = await withUnusedBought(mocked, shopping.sync)
      // Like the backend, a saved change to the plan's dinners or to a list
      // reaches every open phone (#238).
      if (
        answer.changedPlan ||
        new URL(request.url).pathname.includes('/shopping-lists')
      ) {
        options.onShoppingChanged?.()
      }
      return answer.response
    }
    return undefined
  }
}

/**
 * With VITE_MOCK_API=true, answers the provisional endpoints from memory and
 * passes every other request to the real backend. The mock code is imported
 * dynamically, so it stays out of production bundles. Call after
 * configureApiClient().
 */
export async function enableApiMocks(): Promise<void> {
  if (!MOCK_API) return
  const live = await import('@/features/shopping/live-mock')
  live.enableMockLive()
  const mockApi = await createMockApi({
    caller: signedInMember,
    // Pushed to this phone too, the one that made the change (#238).
    onShoppingChanged: () => setTimeout(live.pushShoppingChanged, 0)
  })
  client.setConfig({
    fetch: async (input, init) => {
      const request = new Request(input, init)
      // The mock answers in memory, so Network shows nothing: log instead.
      if (request.url.includes('/shopping-lists')) {
        console.debug('[mock]', request.method, new URL(request.url).pathname)
      }
      const mocked = await mockApi(request)
      if (!mocked) return fetch(request)
      // A little latency, so loading states are visible.
      await new Promise((resolve) => setTimeout(resolve, 300))
      return mocked
    }
  })
}

/** The member Clerk has signed in, or "Du" before Clerk has loaded. */
function signedInMember(): MockCaller {
  const user = (
    window as {
      Clerk?: {
        user?: {
          id: string
          firstName: string | null
        } | null
      }
    }
  ).Clerk?.user
  // Like the backend, an unknown first name is empty (the app shows "Någon").
  return {
    memberId: user?.id ?? MEMBER_YOU,
    name: user ? (user.firstName ?? '') : 'Du'
  }
}

/**
 * The answer, with what the change left of the shopping (`unusedBought`, #80)
 * when it has that field: the contract gives it to every change of the active
 * plan's dinners or of an event, and the plan and event mocks answer null.
 * Which requests those are is the contract's to say, so nothing here lists
 * them. A draft edit has the field too, but it leaves the active plan's lists
 * as they were, so the shopping mock finds nothing left over (null).
 */
async function withUnusedBought(
  response: Response,
  sync: () => Promise<UnusedBought | null>
): Promise<{
  response: Response
  changedPlan: boolean
}> {
  const text = await response.clone().text()
  const body: unknown = text ? JSON.parse(text) : null
  if (
    typeof body !== 'object' ||
    body === null ||
    Array.isArray(body) ||
    !('unusedBought' in body)
  ) {
    return {
      response,
      changedPlan: false
    }
  }
  return {
    response: Response.json(
      {
        ...body,
        unusedBought: await sync()
      },
      {
        status: response.status
      }
    ),
    changedPlan: true
  }
}
