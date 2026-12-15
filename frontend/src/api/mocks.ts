import { client } from '@/api/generated/client.gen'
import { MEMBER_YOU } from '@/api/mock-ids'
import { addDays, today as todayDay } from '@/features/plan/dates'
import type { UnusedBought } from '@/features/plan/unused-bought'

/** True when VITE_MOCK_API=true: endpoints the backend lacks are faked in memory. */
export const MOCK_API = import.meta.env.VITE_MOCK_API === 'true'

/**
 * With VITE_MOCK_API=true, answers the provisional endpoints from memory and
 * passes every other request to the real backend. The mock code is imported
 * dynamically, so it stays out of production bundles. Call after
 * configureApiClient().
 */
export async function enableApiMocks(): Promise<void> {
  if (!MOCK_API) return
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
    { createSettingsMockHandler }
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
    import('@/features/settings/mock-api')
  ])
  // Each feature's small seed, plus the demo data so a plan fills up.
  const ingredientData = seedData()
  ingredientData.storeCategories.push(...demo.demoStoreCategories)
  // The store order starts A–Ö, as the backend's does (#169).
  ingredientData.storeCategories.sort((a, b) =>
    a.name.localeCompare(b.name, 'sv')
  )
  ingredientData.proteinFamilies.push(...demo.demoProteinFamilies)
  ingredientData.ingredients.push(...demo.demoIngredients)
  const recipes = [
    ...seedRecipes(),
    ...demo.demoRecipes
  ]
  const packs = [
    ...seedPacks(),
    ...demo.demoPacks()
  ]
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
  // either re-proposes the days it touches. Events reserve freezer meals.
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
    onChange: (dates) => planHandler.reproposeDays(dates)
  })
  // Ready-made meals check against the recipes' current list.
  const meals = createFreezerMealMockHandler(
    () => recipes,
    [
      ...seedMeals(),
      ...demo.demoMeals()
    ],
    {
      // Reserved by an event, or by a day the planner made (#240).
      plannedFor: (mealId) =>
        events.plannedFor(mealId) ?? planHandler.plannedBy(mealId),
      // The boxes the plans will freeze (#71).
      planned: () => planHandler.plannedMeals(),
      // Taken out of the list while the active plan holds them (#20).
      held: (mealId) => {
        const eventDay = events.plannedFor(mealId)
        return (
          planHandler.holdsMeal(mealId) ||
          (eventDay !== null && eventDay >= todayDay())
        )
      }
    }
  )
  // The shopping lists are built from the active plan when first asked for,
  // and follow its changes (#81).
  const shopping = createShoppingMockHandler({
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
    // The signed-in member shops (#168).
    caller: () => {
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
      return {
        memberId: user?.id ?? MEMBER_YOU,
        name: user?.firstName ?? 'Du'
      }
    }
  })
  const handlers = [
    createMockHandler(ingredientData, {
      inUse: ingredientInUse,
      usage: (id) => ({
        recipeLines: recipes.filter((r) =>
          r.lines.some((l) => l.ingredientId === id)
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
    createUsualItemMockHandler(undefined, () =>
      ingredientData.storeCategories.map((category) => category.id)
    ),
    createCalendarMockHandler(),
    createSettingsMockHandler()
  ]
  const live = await import('@/features/shopping/live-mock')
  live.enableMockLive()
  client.setConfig({
    fetch: async (input, init) => {
      const request = new Request(input, init)
      // The mock answers in memory, so Network shows nothing: log instead.
      if (request.url.includes('/shopping-lists')) {
        console.debug('[mock]', request.method, new URL(request.url).pathname)
      }
      const planChange = changesPlan(request)
      // The lists catch up with the plan as it was, so the answer names only
      // what this change left unused.
      if (planChange) await shopping.sync()
      for (const handle of handlers) {
        let mocked = await handle(request.clone())
        if (mocked && planChange && mocked.ok) {
          mocked = await withUnusedBought(mocked, await shopping.sync())
        }
        if (mocked) {
          // A little latency, so loading states are visible.
          await new Promise((resolve) => setTimeout(resolve, 300))
          // Like the backend, a saved change pushes to every open phone,
          // the one that made it too (#238).
          if (mocked.ok && changesShopping(request, planChange)) {
            setTimeout(live.pushShoppingChanged, 0)
          }
          return mocked
        }
      }
      return fetch(request)
    }
  })
}

/** A change that rebuilds or edits the shopping lists, so the mock pushes. */
function changesShopping(request: Request, planChange: boolean): boolean {
  if (request.method.toUpperCase() === 'GET') return false
  return planChange || new URL(request.url).pathname.includes('/shopping-lists')
}

/**
 * A change to plan days: editing a plan (taking a day's dinner away too),
 * confirming a draft into the active plan, or adding, changing or removing
 * an event. Starting or discarding a draft doesn't change the active plan.
 */
function changesPlan(request: Request): boolean {
  const method = request.method.toUpperCase()
  if (method === 'GET') return false
  const { pathname } = new URL(request.url)
  if (pathname.startsWith('/api/v1/events')) return true
  // Deleting a plan is discarding a draft, but taking away a day's dinner
  // changes the plan.
  if (method === 'DELETE') {
    return /^\/api\/v1\/plans\/[^/]+\/days\/[^/]+\/dinner$/.test(pathname)
  }
  return /^\/api\/v1\/plans\/[^/]+\/.+/.test(pathname)
}

/**
 * The answer with the warning about bought ingredients the change left
 * unused (#81). A 204 becomes a 200 with only the warning.
 */
async function withUnusedBought(
  response: Response,
  unusedBought: UnusedBought | null
): Promise<Response> {
  if (response.status === 204) {
    return Response.json({
      unusedBought
    })
  }
  const body = await response.json()
  return Response.json(
    {
      ...body,
      unusedBought
    },
    {
      status: response.status
    }
  )
}
