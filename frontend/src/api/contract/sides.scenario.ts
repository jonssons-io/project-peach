// Several sides per dinner (#337): sides that are always served, varied ones
// the planner picks one of, what a day makes of each, and what reads them.
import { expect } from 'vitest'
import { amounts, type Kitchen, kitchen, lists } from './kitchen'
import { behaviour, type Household, scenario } from './scenario'

const ingredient = (k: Kitchen, name: string) => ({
  kind: 'ingredient',
  ingredientId: k.ingredients[name]
})
const recipe = (k: Kitchen, name: string) => ({
  kind: 'recipe',
  recipeId: k.recipes[name]
})

/**
 * Jerk Pork for 3, always with Coleslaw for 5 and with 300 g rice or 150 g
 * broccoli, planned today for 4.
 */
async function jerkPork(household: Household) {
  const k = await kitchen(household)
  for (const name of [
    'Fläsk',
    'Vitkål',
    'Ris',
    'Broccoli'
  ]) {
    await k.ingredient(
      name,
      name === 'Ris'
        ? {
            freezerMode: 'loose'
          }
        : {}
    )
  }
  await k.recipe(
    'Coleslaw',
    {
      Vitkål: 400
    },
    {
      isSide: true
    }
  )
  const sides = [
    {
      ...ingredient(k, 'Ris'),
      always: false,
      amount: 300
    },
    {
      ...recipe(k, 'Coleslaw'),
      always: true,
      servings: 5
    },
    {
      ...ingredient(k, 'Broccoli'),
      always: false,
      amount: 150
    }
  ]
  await k.recipe(
    'Jerk Pork',
    {
      Fläsk: 600
    },
    {
      servings: 3,
      sides
    }
  )
  const plan = await k.plan([
    'Jerk Pork'
  ])
  const path = `/api/v1/plans/${plan}/days/${k.today}`
  const setSides = (...chosen: Record<string, unknown>[]) =>
    household.send('PUT', `${path}/sides`, {
      sides: chosen
    })
  return {
    k,
    sides,
    setSides
  }
}

behaviour('Several sides', () => {
  scenario(
    'a recipe answers its sides as they were sent, and a save as read keeps them',
    async (household) => {
      const { k, sides } = await jerkPork(household)
      const path = `/api/v1/recipes/${k.recipes['Jerk Pork']}`
      const { id: _, ...body } = (await household.send('GET', path)).body

      expect(body.sides).toEqual(sides)
      const saved = await household.send('PUT', path, body)

      expect(saved.status).toBe(200)
      expect(saved.body.sides).toEqual(sides)
    }
  )

  scenario('a new plain side needs an amount', async (household) => {
    const { k } = await jerkPork(household)
    const path = `/api/v1/recipes/${k.recipes['Jerk Pork']}`
    const { id: _, ...body } = (await household.send('GET', path)).body

    const refused = await household.send('PUT', path, {
      ...body,
      sides: [
        {
          ...ingredient(k, 'Vitkål'),
          always: true,
          amount: null
        }
      ]
    })

    expect(refused.status).toBe(422)
  })

  scenario(
    'a side without always, or a plain side without an amount, is refused',
    async (household) => {
      const { k, sides } = await jerkPork(household)
      const path = `/api/v1/recipes/${k.recipes['Jerk Pork']}`
      const { id: _, ...body } = (await household.send('GET', path)).body
      const save = (side: Record<string, unknown>) =>
        household.send('PUT', path, {
          ...body,
          sides: [
            side
          ]
        })
      const plain = ingredient(k, 'Vitkål')

      const refused = [
        await save({
          ...plain,
          amount: 100
        }),
        await save({
          ...recipe(k, 'Coleslaw'),
          servings: 5
        }),
        await save({
          ...plain,
          always: true
        })
      ]

      expect(refused.map((answer) => answer.status)).toEqual([
        422,
        422,
        422
      ])
      // Nothing was saved, and the same side with both is.
      expect((await household.send('GET', path)).body.sides).toEqual(sides)
      const whole = {
        ...plain,
        always: true,
        amount: 100
      }
      const saved = await save(whole)
      expect(saved.status, JSON.stringify(saved.body)).toBe(200)
      expect(saved.body.sides).toEqual([
        whole
      ])
    }
  )

  scenario(
    'a planned dinner has every always side and one varied, scaled to its servings',
    async (household) => {
      const { k, setSides } = await jerkPork(household)

      const { active } = (await household.send('GET', '/api/v1/plans/current'))
        .body
      expect(
        active.days[0].dinner.sides.map(
          (side: { always: boolean }) => side.always
        )
      ).toEqual([
        true,
        false
      ])

      const set = await setSides(ingredient(k, 'Ris'), recipe(k, 'Coleslaw'))
      expect(set.status, JSON.stringify(set.body)).toBe(200)
      const { dinner } = set.body.days[0]
      expect(dinner.servings).toBe(4)
      expect(dinner.sides).toMatchObject([
        {
          ...recipe(k, 'Coleslaw'),
          always: true,
          servings: 6.6667,
          leftovers: false,
          needsCooking: true
        },
        {
          ...ingredient(k, 'Ris'),
          always: false,
          amount: 400,
          leftovers: false,
          needsCooking: false
        }
      ])
    }
  )

  scenario(
    "a day's sides are the recipe's, each once, with at most one varied",
    async (household) => {
      const { k, setSides } = await jerkPork(household)

      const refused = [
        await setSides(ingredient(k, 'Ris'), ingredient(k, 'Broccoli')),
        await setSides(recipe(k, 'Coleslaw'), recipe(k, 'Coleslaw')),
        await setSides(ingredient(k, 'Vitkål'))
      ]
      const none = await setSides()

      expect(refused.map((answer) => answer.status)).toEqual([
        422,
        422,
        422
      ])
      expect(none.status).toBe(200)
      expect(none.body.days[0].dinner.sides).toEqual([])
    }
  )

  scenario(
    'every side is shopped for and claims its packs',
    async (household) => {
      const { k, setSides } = await jerkPork(household)
      // The dinner has broccoli when the rice is frozen, so the change to
      // rice is what takes the pack out, whichever side the planner picked.
      await setSides(recipe(k, 'Coleslaw'), ingredient(k, 'Broccoli'))
      const pack = await k.pack('Ris', 250)

      const set = await setSides(recipe(k, 'Coleslaw'), ingredient(k, 'Ris'))

      expect(set.body.days[0].dinner.packs).toMatchObject([
        {
          packId: pack,
          amount: 250
        }
      ])
      const [list] = await lists(household)
      // Fläsk 600 × 4 ÷ 3, Vitkål 400 × (5 ÷ 4) × (4 ÷ 3), and 400 g rice less the pack.
      expect(amounts(list.items)).toEqual({
        Fläsk: 800,
        Vitkål: 666.6667,
        Ris: 150
      })
    }
  )
})
