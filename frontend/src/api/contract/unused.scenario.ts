// What no recipe uses (#391): a recipe, an ingredient and a freezer pack group
// say it themselves, worked out from the recipes on every read.
import { expect } from 'vitest'
import { kitchen } from './kitchen'
import { behaviour, type Household, scenario } from './scenario'

const list = async (household: Household, path: string) =>
  (await household.send('GET', `/api/v1/${path}`)).body as {
    id: string
    ingredientId: string
    unused: unknown
  }[]

behaviour('Unused', () => {
  scenario(
    'a side no main has is unused, and so is what only it has',
    async (household) => {
      const k = await kitchen(household)
      for (const name of [
        'Lax',
        'Vitkål',
        'Potatis',
        'Korv',
        'Broccoli'
      ]) {
        await k.ingredient(name, {
          freezerMode: 'wholePack'
        })
        await k.pack(name, 500)
      }
      await k.recipe(
        'Coleslaw',
        {
          Vitkål: 500
        },
        {
          isSide: true
        }
      )
      await k.recipe(
        'Mos',
        {
          Potatis: 500
        },
        {
          isSide: true
        }
      )
      const sides = [
        {
          kind: 'recipe',
          recipeId: k.recipes.Mos,
          always: true,
          servings: null
        },
        {
          kind: 'ingredient',
          ingredientId: k.ingredients.Broccoli,
          always: false,
          amount: 400
        }
      ]
      await k.recipe(
        'Korv med mos',
        {
          Korv: 400
        },
        {
          sides
        }
      )

      const unused = async () => {
        const recipes = await list(household, 'recipes')
        const ingredients = await list(household, 'ingredients')
        const packs = await list(household, 'freezer-packs')
        const of = (name: string) => {
          const id = k.ingredients[name]
          const own = ingredients.find((i) => i.id === id)?.unused
          // The freezer says the same as the ingredient.
          expect(packs.find((g) => g.ingredientId === id)?.unused).toEqual(own)
          return own
        }
        return {
          recipes: Object.keys(k.recipes).filter(
            (name) =>
              recipes.find((r) => r.id === k.recipes[name])?.unused === true
          ),
          lax: of('Lax'),
          vitkal: of('Vitkål'),
          potatis: of('Potatis'),
          korv: of('Korv'),
          broccoli: of('Broccoli')
        }
      }

      const before = {
        recipes: [
          'Coleslaw'
        ],
        lax: {
          sides: []
        },
        vitkal: {
          sides: [
            {
              recipeId: k.recipes.Coleslaw,
              name: 'Coleslaw'
            }
          ]
        },
        potatis: null,
        korv: null,
        broccoli: null
      }
      expect(await unused()).toEqual(before)

      // A main gets the side, and then loses it.
      const main = (
        await household.send(
          'GET',
          `/api/v1/recipes/${k.recipes['Korv med mos']}`
        )
      ).body
      const save = async (withSides: unknown[]) =>
        expect(
          (
            await household.send('PUT', `/api/v1/recipes/${main.id}`, {
              ...main,
              sides: withSides
            })
          ).status
        ).toBe(200)
      await save([
        ...sides,
        {
          kind: 'recipe',
          recipeId: k.recipes.Coleslaw,
          always: false,
          servings: null
        }
      ])
      expect(await unused()).toEqual({
        ...before,
        recipes: [],
        vitkal: null
      })
      await save(sides)
      expect(await unused()).toEqual(before)
    }
  )
})
