// Leftovers per side (#339): a leftovers day eats some of its sides as
// leftovers and makes the others itself, and the cooking day follows.
import { expect } from 'vitest'
import { amounts, kitchen, lists } from './kitchen'
import {
  behaviour,
  type Household,
  plusDays,
  scenario,
  weekdayOf
} from './scenario'

/**
 * Jerk Pork for 3, always with Coleslaw for 5 (leftover friendly) and mash
 * for 3 (not), cooked today for 3. Tomorrow eats its leftovers for 3.
 * Mash takes `mashMinutes` to make.
 */
async function jerkPork(household: Household, mashMinutes = 30) {
  const k = await kitchen(household)
  const { today } = k
  const tomorrow = plusDays(today, 1)
  const settings = (await household.send('GET', '/api/v1/settings')).body
  await household.send('PUT', '/api/v1/settings', {
    ...settings,
    defaultServings: 3
  })
  for (const name of [
    'Fläsk',
    'Vitkål',
    'Potatis'
  ]) {
    await k.ingredient(name)
  }
  await k.recipe(
    'Coleslaw',
    {
      Vitkål: 100
    },
    {
      servings: 1,
      isSide: true,
      leftoverFriendly: true
    }
  )
  await k.recipe(
    'Mos',
    {
      Potatis: 200
    },
    {
      servings: 1,
      cookingMinutes: mashMinutes,
      isSide: true
    }
  )
  const side = (name: string) => ({
    kind: 'recipe',
    recipeId: k.recipes[name]
  })
  await k.recipe(
    'Jerk Pork',
    {
      Fläsk: 600
    },
    {
      servings: 3,
      sides: [
        {
          ...side('Coleslaw'),
          always: true,
          servings: 5
        },
        {
          ...side('Mos'),
          always: true,
          servings: 3
        }
      ]
    }
  )
  const event = await household.send('POST', '/api/v1/events', {
    kind: 'needLeftovers',
    date: tomorrow,
    note: null,
    source: {
      from: 'day',
      date: today
    }
  })
  expect(event.status, JSON.stringify(event.body)).toBe(201)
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
  const setSides = (day: string, ...sides: Record<string, unknown>[]) =>
    household.send('PUT', `/api/v1/plans/${draft.body.id}/days/${day}/sides`, {
      sides
    })
  const made = (name: string, servings: number, leftovers: boolean) => ({
    ...side(name),
    always: true,
    servings,
    leftovers,
    // Both side recipes take time (#413).
    needsCooking: !leftovers
  })
  const tomorrowNow = async () =>
    (await household.send('GET', '/api/v1/plans/current')).body.active.days[1]
  return {
    days: plan.body.days,
    tomorrowNow,
    today,
    tomorrow,
    side,
    made,
    setSides
  }
}

behaviour('Leftovers per side', () => {
  scenario(
    'a leftover-friendly side is made for both days, and another only for the day that makes it',
    async (household) => {
      const { days, made } = await jerkPork(household)

      expect(
        days.map(
          (day: {
            dinner: {
              servings: number
            }
          }) => day.dinner.servings
        )
      ).toEqual([
        6,
        3
      ])
      expect(days[0].dinner.sides).toMatchObject([
        made('Coleslaw', 10, false),
        made('Mos', 3, false)
      ])
      expect(days[1].dinner.sides).toMatchObject([
        made('Coleslaw', 5, true),
        made('Mos', 3, false)
      ])
      const [list] = await lists(household)
      // Coleslaw for 10 today, and mash for 3 on each day.
      expect(amounts(list.items)).toEqual({
        Fläsk: 1200,
        Vitkål: 1000,
        Potatis: 1200
      })
    }
  )

  scenario(
    'the household switches a side between leftovers and made that day',
    async (household) => {
      const { tomorrow, side, made, setSides } = await jerkPork(household)

      const switched = await setSides(
        tomorrow,
        {
          ...side('Coleslaw'),
          leftovers: false
        },
        {
          ...side('Mos'),
          leftovers: true
        }
      )
      // Left out keeps what each side is.
      const same = await setSides(tomorrow, side('Coleslaw'), side('Mos'))

      expect(switched.status, JSON.stringify(switched.body)).toBe(200)
      expect(switched.body.days[0].dinner.sides).toMatchObject([
        made('Coleslaw', 5, false),
        made('Mos', 6, false)
      ])
      expect(switched.body.days[1].dinner.sides).toMatchObject([
        made('Coleslaw', 5, false),
        made('Mos', 3, true)
      ])
      expect(same.body.days).toEqual(switched.body.days)
    }
  )

  scenario(
    'a side can be eaten as leftovers only when the cooking day makes it',
    async (household) => {
      const { today, tomorrow, side, made, setSides } =
        await jerkPork(household)
      const leftovers = (name: string) => ({
        ...side(name),
        leftovers: true
      })

      const onCookingDay = await setSides(today, leftovers('Coleslaw'))
      const removed = await setSides(today, side('Mos'))
      const missing = await setSides(tomorrow, leftovers('Coleslaw'))
      const back = await setSides(today, side('Mos'), side('Coleslaw'))

      expect(onCookingDay.status).toBe(422)
      expect(removed.body.days[1].dinner.sides).toMatchObject([
        made('Mos', 3, false)
      ])
      expect(missing.status).toBe(422)
      expect(back.body.days[1].dinner.sides).toMatchObject([
        made('Coleslaw', 5, true),
        made('Mos', 3, false)
      ])
    }
  )

  scenario(
    'each side says whether it can be leftovers, as the change is accepted (#430)',
    async (household) => {
      const { days, tomorrowNow, today, tomorrow, side, setSides } =
        await jerkPork(household)
      type Day = {
        dinner: {
          sides: {
            recipeId: string
            canBeLeftovers: boolean
          }[]
        }
      }
      const said = (day: Day) =>
        day.dinner.sides.map((s) => [
          s.recipeId,
          s.canBeLeftovers
        ])
      const coleslaw = side('Coleslaw').recipeId
      const mash = side('Mos').recipeId

      // The day that cooks them, then the one that eats Coleslaw and makes the
      // mash, which isn't leftover friendly.
      expect(said(days[0])).toEqual([
        [
          coleslaw,
          false
        ],
        [
          mash,
          false
        ]
      ])
      expect(said(days[1])).toEqual([
        [
          coleslaw,
          true
        ],
        [
          mash,
          true
        ]
      ])

      // A side only the leftovers day has can't be leftovers.
      await setSides(today, side('Mos'))
      const own = await setSides(tomorrow, side('Mos'), {
        ...side('Coleslaw'),
        leftovers: false
      })
      expect(own.status, JSON.stringify(own.body)).toBe(200)
      expect(
        new Map(
          said(own.body.days[1]) as [
            string,
            boolean
          ][]
        )
      ).toEqual(
        new Map([
          [
            mash,
            true
          ],
          [
            coleslaw,
            false
          ]
        ])
      )
      expect(said(await tomorrowNow())).toEqual(said(own.body.days[1]))
      const eaten = await setSides(
        tomorrow,
        {
          ...side('Mos'),
          leftovers: true
        },
        side('Coleslaw')
      )
      const refused = await setSides(tomorrow, side('Mos'), {
        ...side('Coleslaw'),
        leftovers: true
      })
      expect(eaten.status, JSON.stringify(eaten.body)).toBe(200)
      expect(refused.status).toBe(422)
    }
  )

  scenario(
    'a side that takes too long on a leftovers day is named in its broken rule',
    async (household) => {
      const { tomorrow, tomorrowNow, side, setSides } = await jerkPork(
        household,
        45
      )
      const settings = (await household.send('GET', '/api/v1/settings')).body
      const limited = await household.send('PUT', '/api/v1/settings', {
        ...settings,
        maxCookingMinutes: {
          ...settings.maxCookingMinutes,
          [weekdayOf(tomorrow)]: 20
        }
      })
      expect(limited.status, JSON.stringify(limited.body)).toBe(200)

      expect((await tomorrowNow()).brokenRules).toEqual([
        {
          rule: 'weekdayTime',
          maxMinutes: 20,
          side: {
            recipeId: side('Mos').recipeId,
            cookingMinutes: 45
          }
        }
      ])

      // Eaten as leftovers it takes no time.
      await setSides(tomorrow, side('Coleslaw'), {
        ...side('Mos'),
        leftovers: true
      })
      expect((await tomorrowNow()).brokenRules).toEqual([])
    }
  )

  scenario('a freezer day makes its sides', async (household) => {
    const k = await kitchen(household)
    await k.ingredient('Fläsk')
    await k.ingredient('Vitkål')
    await k.recipe(
      'Coleslaw',
      {
        Vitkål: 400
      },
      {
        isSide: true,
        leftoverFriendly: true
      }
    )
    await k.recipe(
      'Jerk Pork',
      {
        Fläsk: 600
      },
      {
        freezable: true,
        side: 'Coleslaw'
      }
    )
    const meal = await k.meal('Jerk Pork', 4)
    await k.plan([
      null
    ])
    const event = await household.send('POST', '/api/v1/events', {
      date: k.today,
      kind: 'needLeftovers',
      source: {
        from: 'freezer',
        mealIds: [
          meal
        ]
      },
      note: null
    })
    expect(event.status, JSON.stringify(event.body)).toBe(201)

    const { active } = (await household.send('GET', '/api/v1/plans/current'))
      .body
    expect(active.days[0].dinner.sides).toMatchObject([
      {
        recipeId: k.recipes.Coleslaw,
        servings: 4,
        leftovers: false,
        canBeLeftovers: false
      }
    ])
  })

  scenario(
    'a leftovers day eats from a dinner added by hand before the plan',
    async (household) => {
      const k = await kitchen(household)
      await k.ingredient('Fläsk')
      await k.ingredient('Vitkål')
      await k.recipe(
        'Coleslaw',
        {
          Vitkål: 400
        },
        {
          isSide: true,
          leftoverFriendly: true
        }
      )
      await k.recipe(
        'Jerk Pork',
        {
          Fläsk: 600
        },
        {
          side: 'Coleslaw'
        }
      )
      const placed = await household.send(
        'PUT',
        `/api/v1/plans/days/${k.today}/dinner`,
        {
          recipeId: k.recipes['Jerk Pork']
        }
      )
      expect(placed.status, JSON.stringify(placed.body)).toBe(200)
      const first = plusDays(k.today, 1)
      await k.plan(
        [
          null
        ],
        first
      )
      const event = await household.send('POST', '/api/v1/events', {
        date: first,
        kind: 'needLeftovers',
        source: {
          from: 'day',
          date: k.today
        },
        note: null
      })
      expect(event.status, JSON.stringify(event.body)).toBe(201)

      const { active } = (await household.send('GET', '/api/v1/plans/current'))
        .body
      expect(active.days[0].dinner.leftoversOf).toBe(k.today)
      expect(active.days[0].dinner.sides).toMatchObject([
        {
          recipeId: k.recipes.Coleslaw,
          servings: 4,
          leftovers: true,
          // The dinner that makes it is outside the plan (#430).
          canBeLeftovers: true
        }
      ])
      const [cooked] = (
        await household.send(
          'GET',
          `/api/v1/plans/days?from=${k.today}&to=${k.today}`
        )
      ).body
      expect(cooked.dinner).toMatchObject({
        servings: 8,
        extra: null
      })
      expect(cooked.dinner.sides).toMatchObject([
        {
          recipeId: k.recipes.Coleslaw,
          servings: 8,
          leftovers: false,
          canBeLeftovers: false
        }
      ])
    }
  )
})
