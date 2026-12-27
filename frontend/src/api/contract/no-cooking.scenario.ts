// Days without cooking (#342): nothing with a cooking time is made on the
// day, so it eats leftovers, ready-made meals or a main that takes 0 minutes.
import { expect } from 'vitest'
import { amounts, kitchen, lists, type RecipeSpec } from './kitchen'
import { behaviour, type Household, plusDays, scenario } from './scenario'

/**
 * A household of 3 that doesn't cook double, with these side recipes for 1:
 * Coleslaw (15 minutes, leftover friendly), Mos (30), Rostade morötter (25)
 * and Tomatsallad (0). Tomorrow has the event.
 */
async function warmingUp(household: Household) {
  const k = await kitchen(household)
  const { today } = k
  const tomorrow = plusDays(today, 1)
  const settings = (await household.send('GET', '/api/v1/settings')).body
  await household.send('PUT', '/api/v1/settings', {
    ...settings,
    defaultServings: 3,
    alwaysMakeLeftovers: false
  })
  for (const name of [
    'Fläsk',
    'Vitkål',
    'Potatis',
    'Morot',
    'Tomat',
    'Gurka',
    'Bröd'
  ]) {
    await k.ingredient(name)
  }
  const sideRecipe = (
    name: string,
    ingredient: string,
    cookingMinutes: number,
    leftoverFriendly = false
  ) =>
    k.recipe(
      name,
      {
        [ingredient]: 100
      },
      {
        servings: 1,
        isSide: true,
        cookingMinutes,
        leftoverFriendly
      }
    )
  await sideRecipe('Coleslaw', 'Vitkål', 15, true)
  await sideRecipe('Mos', 'Potatis', 30)
  await sideRecipe('Rostade morötter', 'Morot', 25)
  await sideRecipe('Tomatsallad', 'Tomat', 0)

  const addEvent = async (body: Record<string, unknown>) => {
    const event = await household.send('POST', '/api/v1/events', {
      note: null,
      ...body
    })
    expect(event.status, JSON.stringify(event.body)).toBe(201)
    return event.body
  }
  await addEvent({
    kind: 'noCooking',
    date: tomorrow
  })
  const side = (name: string, always = true) => ({
    kind: 'recipe',
    recipeId: k.recipes[name],
    always
  })
  return {
    ...k,
    tomorrow,
    addEvent,
    side,
    /** A leftover-friendly main of 600 g pork for 3. */
    main: (name: string, sides: RecipeSpec['sides'], spec: RecipeSpec = {}) =>
      k.recipe(
        name,
        {
          Fläsk: 600
        },
        {
          servings: 3,
          leftoverFriendly: true,
          sides,
          ...spec
        }
      ),
    /** Today and tomorrow as the planner fills them, confirmed. */
    async planned() {
      const draft = await household.send('POST', '/api/v1/plans', {
        firstDay: today,
        lastDay: tomorrow,
        keepLaterDinners: true
      })
      expect(draft.status, JSON.stringify(draft.body)).toBe(201)
      const plan = await household.send(
        'POST',
        `/api/v1/plans/${draft.body.id}/confirm`
      )
      expect(plan.status, JSON.stringify(plan.body)).toBe(200)
      return plan.body
    }
  }
}

/** Why a day without cooking is empty. */
const NOTHING_FITS = {
  reasons: [
    {
      rule: 'noCooking',
      mainCookingMinutes: null,
      sides: []
    }
  ]
}

behaviour('Days without cooking', () => {
  scenario('a recipe can have a cooking time of 0', async (household) => {
    const { recipes } = await warmingUp(household)

    const salad = await household.send(
      'GET',
      `/api/v1/recipes/${recipes.Tomatsallad}`
    )

    expect(salad.body.cookingMinutes).toBe(0)
  })

  scenario(
    'an always side that needs cooking rules the recipe out, and the day is empty and says why',
    async (household) => {
      const { main, side, planned } = await warmingUp(household)
      await main('Jerk Pork', [
        side('Coleslaw'),
        side('Mos')
      ])

      const { days } = await planned()

      expect(days[0].dinner.servings).toBe(3)
      expect(days[1].dinner).toBeNull()
      expect(days[1].noSuitableOption).toEqual(NOTHING_FITS)
    }
  )

  scenario(
    'leftovers of the main and its leftover-friendly side, cooked bigger the day before',
    async (household) => {
      const { today, main, side, planned } = await warmingUp(household)
      await main('Jerk Pork', [
        side('Coleslaw')
      ])

      const { days } = await planned()

      expect(days[0].dinner.servings).toBe(6)
      expect(days[1].dinner).toMatchObject({
        leftoversOf: today,
        servings: 3,
        sides: [
          {
            ...side('Coleslaw'),
            leftovers: true
          }
        ]
      })
      expect(days[1].noSuitableOption).toBeNull()
    }
  )

  scenario(
    'a plain ingredient is served and bought for the day',
    async (household) => {
      const { ingredients, main, planned } = await warmingUp(household)
      const cucumber = {
        kind: 'ingredient',
        ingredientId: ingredients.Gurka,
        always: true,
        amount: 300
      }
      await main('Gryta', [
        cucumber
      ])

      const { days } = await planned()
      const [list] = await lists(household)

      expect(days[1].dinner.sides).toMatchObject([
        {
          kind: 'ingredient',
          ingredientId: ingredients.Gurka,
          leftovers: false
        }
      ])
      // The stew for both days, and 300 g of cucumber for each.
      expect(amounts(list.items)).toEqual({
        Fläsk: 1200,
        Gurka: 600
      })
    }
  )

  scenario(
    'a dinner says which of its sides the day has to cook (#413)',
    async (household) => {
      const { today, ingredients, recipes, main, side, planned } =
        await warmingUp(household)
      await main('Gryta', [
        side('Coleslaw'),
        side('Tomatsallad'),
        {
          kind: 'ingredient',
          ingredientId: ingredients.Gurka,
          always: true,
          amount: 300
        }
      ])
      const needsCooking = (day: {
        dinner: {
          sides: {
            needsCooking: boolean
          }[]
        }
      }) => day.dinner.sides.map((s) => s.needsCooking)

      const plan = await planned()
      const path = `/api/v1/recipes/${recipes.Tomatsallad}`
      const salad = (await household.send('GET', path)).body
      const saved = await household.send('PUT', path, {
        ...salad,
        cookingMinutes: 10
      })
      expect(saved.status, JSON.stringify(saved.body)).toBe(200)
      const after = await household.send('GET', '/api/v1/plans/current')

      // Coleslaw takes 15 minutes, and the second day eats it as leftovers.
      expect(plan.days[1].dinner.leftoversOf).toBe(today)
      expect(needsCooking(plan.days[0])).toEqual([
        true,
        false,
        false
      ])
      expect(needsCooking(plan.days[1])).toEqual([
        false,
        false,
        false
      ])
      // It follows the recipe as it is now.
      expect(after.status, JSON.stringify(after.body)).toBe(200)
      expect(needsCooking(after.body.active.days[0])).toEqual([
        true,
        true,
        false
      ])
      expect(needsCooking(after.body.active.days[1])).toEqual([
        false,
        true,
        false
      ])
    }
  )

  scenario(
    'the varied side is one that needs no cooking',
    async (household) => {
      const { today, main, side, planned } = await warmingUp(household)
      await main('Gryta', [
        side('Rostade morötter', false),
        side('Tomatsallad', false)
      ])

      const { days } = await planned()

      expect(days[1].dinner).toMatchObject({
        leftoversOf: today,
        sides: [
          {
            ...side('Tomatsallad', false),
            leftovers: false
          }
        ]
      })
    }
  )

  scenario(
    'with no leftovers to eat, the day gets a ready-made meal before a main that takes 0 minutes',
    async (household) => {
      const { recipes, main, meal, planned } = await warmingUp(household)
      await main('Smörgåsar', [], {
        cookingMinutes: 0,
        leftoverFriendly: false
      })
      const first = await planned()
      await main('Lasagne', [], {
        freezable: true,
        leftoverFriendly: false
      })
      await meal('Lasagne', 3)
      const second = await planned()

      expect(first.days[1].dinner.recipeId).toBe(recipes.Smörgåsar)
      expect(second.days[1].dinner.recipeId).toBe(recipes.Lasagne)
      expect(second.days[1].dinner.fromFreezer).toHaveLength(1)
    }
  )

  scenario(
    'with the leftovers the household chose, a side that needs cooking is kept and flagged until it changes',
    async (household) => {
      const { today, tomorrow, recipes, main, side, addEvent, planned } =
        await warmingUp(household)
      await main('Jerk Pork', [
        side('Mos')
      ])
      await addEvent({
        kind: 'needLeftovers',
        date: tomorrow,
        source: {
          from: 'day',
          date: today
        }
      })
      const plan = await planned()

      const switched = await household.send(
        'PUT',
        `/api/v1/plans/${plan.id}/days/${tomorrow}/sides`,
        {
          sides: [
            {
              kind: 'recipe',
              recipeId: recipes.Mos,
              leftovers: true
            }
          ]
        }
      )

      expect(plan.days[1].dinner.leftoversOf).toBe(today)
      expect(plan.days[1].brokenRules).toMatchObject([
        {
          rule: 'noCooking',
          mainCookingMinutes: null,
          sides: [
            {
              recipeId: recipes.Mos,
              cookingMinutes: 30
            }
          ]
        }
      ])
      expect(switched.status, JSON.stringify(switched.body)).toBe(200)
      expect(switched.body.days[1].brokenRules).toEqual([])
    }
  )

  scenario(
    'a recipe that needs cooking can’t be placed on the day',
    async (household) => {
      const { tomorrow, recipes, main, planned } = await warmingUp(household)
      await main('Smörgåsar', [], {
        cookingMinutes: 0
      })
      await main('Gryta', [])
      const plan = await planned()
      const place = (name: string) =>
        household.send(
          'PUT',
          `/api/v1/plans/${plan.id}/days/${tomorrow}/dinner`,
          {
            recipeId: recipes[name]
          }
        )

      const refused = await place('Gryta')
      const placed = await place('Smörgåsar')

      expect(refused.status).toBe(422)
      expect(refused.body.code).toBe('needsCooking')
      expect(placed.status, JSON.stringify(placed.body)).toBe(200)
      expect(placed.body.days[1].dinner.recipeId).toBe(recipes.Smörgåsar)
    }
  )

  scenario(
    'the event shares a day only with leftovers and more servings',
    async (household) => {
      const { tomorrow, addEvent } = await warmingUp(household)

      const limited = await household.send('POST', '/api/v1/events', {
        kind: 'limitedTime',
        date: tomorrow,
        note: null,
        maxMinutes: 20
      })
      await addEvent({
        kind: 'moreServings',
        date: tomorrow,
        servings: 6
      })

      expect(limited.status).toBe(409)
      expect(limited.body.code).toBe('eventKindsClash')
    }
  )
})
