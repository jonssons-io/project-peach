import { client } from '@/api/generated/client.gen'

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
    { createFreezerMockHandler },
    { createFreezerMealMockHandler },
    { createRecipeMockHandler, seedRecipes },
    { createPlanMockHandler }
  ] = await Promise.all([
    import('@/features/ingredients/mock-api'),
    import('@/features/freezer/mock-api'),
    import('@/features/freezer/meals-mock-api'),
    import('@/features/recipes/mock-api'),
    import('@/features/plan/mock-api')
  ])
  const ingredientData = seedData()
  const recipes = seedRecipes()
  const handlers = [
    createMockHandler(ingredientData),
    // The freezer checks packs against the ingredients' current list.
    createFreezerMockHandler(() => ingredientData.ingredients),
    // Recipes check their main protein against the ingredients' list.
    createRecipeMockHandler(recipes, () => ingredientData.ingredients),
    // Ready-made meals check against the recipes' current list.
    createFreezerMealMockHandler(() => recipes),
    // The planner picks from the recipe bank as it is now.
    createPlanMockHandler({
      recipes: () => recipes
    })
  ]
  client.setConfig({
    fetch: async (input, init) => {
      const request = new Request(input, init)
      for (const handle of handlers) {
        const mocked = await handle(request.clone())
        if (mocked) {
          // A little latency, so loading states are visible.
          await new Promise((resolve) => setTimeout(resolve, 300))
          return mocked
        }
      }
      return fetch(request)
    }
  })
}
