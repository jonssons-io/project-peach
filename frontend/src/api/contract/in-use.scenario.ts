// In use (contract: `409` with `code` `inUse`): what something in the
// household still uses can't be removed. Once nothing uses it, it can.
import { expect } from 'vitest'
import { kitchen } from './kitchen'
import { behaviour, scenario } from './scenario'

behaviour('In use', () => {
  scenario(
    'an ingredient a recipe line uses is 409 until the recipe is gone',
    async (household) => {
      const k = await kitchen(household)
      await k.ingredient('Lök')
      await k.recipe('Soppa', {
        Lök: 100
      })

      const refused = await household.send(
        'DELETE',
        `/api/v1/ingredients/${k.ingredients.Lök}`
      )
      expect(refused.status).toBe(409)
      expect(refused.body.code).toBe('inUse')

      const recipe = await household.send(
        'DELETE',
        `/api/v1/recipes/${k.recipes.Soppa}`
      )
      expect(recipe.status).toBe(204)
      const removed = await household.send(
        'DELETE',
        `/api/v1/ingredients/${k.ingredients.Lök}`
      )
      expect(removed.status).toBe(204)
    }
  )

  scenario(
    'an ingredient with a pack in the freezer is 409 until the pack is gone',
    async (household) => {
      const k = await kitchen(household)
      await k.ingredient('Fisk', {
        freezerMode: 'wholePack'
      })
      const pack = await k.pack('Fisk', 400)

      const refused = await household.send(
        'DELETE',
        `/api/v1/ingredients/${k.ingredients.Fisk}`
      )
      expect(refused.status).toBe(409)
      expect(refused.body.code).toBe('inUse')

      expect(
        (await household.send('DELETE', `/api/v1/freezer-packs/${pack}`)).status
      ).toBe(204)
      const removed = await household.send(
        'DELETE',
        `/api/v1/ingredients/${k.ingredients.Fisk}`
      )
      expect(removed.status).toBe(204)
    }
  )

  scenario(
    'a recipe with ready-made meals in the freezer is 409 until they are gone',
    async (household) => {
      const k = await kitchen(household)
      await k.ingredient('Salt')
      await k.recipe(
        'Lasagne',
        {
          Salt: 5
        },
        {
          freezable: true
        }
      )
      const meal = await k.meal('Lasagne', 2)

      const refused = await household.send(
        'DELETE',
        `/api/v1/recipes/${k.recipes.Lasagne}`
      )
      expect(refused.status).toBe(409)
      expect(refused.body.code).toBe('inUse')

      expect(
        (await household.send('DELETE', `/api/v1/freezer-meals/${meal}`)).status
      ).toBe(204)
      const removed = await household.send(
        'DELETE',
        `/api/v1/recipes/${k.recipes.Lasagne}`
      )
      expect(removed.status).toBe(204)
    }
  )
})
