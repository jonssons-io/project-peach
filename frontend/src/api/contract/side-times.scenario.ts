// A side's cooking time on cooking days (#361): the main and its sides are
// cooked at the same time, so a day takes as long as the slowest of them.
import { expect } from 'vitest'
import { type Kitchen, kitchen } from './kitchen'
import {
  backendBehaviour,
  type Household,
  plusDays,
  scenario,
  weekdayOf
} from './scenario'

/**
 * Side recipes for Sallad (10 minutes), Mos (45) and Gratäng (60), and a day
 * limit of `limit` minutes today.
 */
async function sideTimes(household: Household, limit: number) {
  const k = await kitchen(household)
  for (const name of [
    'Fläsk',
    'Potatis'
  ]) {
    await k.ingredient(name)
  }
  for (const [name, cookingMinutes] of [
    [
      'Sallad',
      10
    ],
    [
      'Mos',
      45
    ],
    [
      'Gratäng',
      60
    ]
  ] as const) {
    await k.recipe(
      name,
      {
        Potatis: 100
      },
      {
        isSide: true,
        cookingMinutes
      }
    )
  }
  await limitOn(household, k.today, limit)
  return k
}

async function limitOn(household: Household, day: string, minutes: number) {
  const settings = (await household.send('GET', '/api/v1/settings')).body
  const saved = await household.send('PUT', '/api/v1/settings', {
    ...settings,
    maxCookingMinutes: {
      ...settings.maxCookingMinutes,
      [weekdayOf(day)]: minutes
    }
  })
  expect(saved.status, JSON.stringify(saved.body)).toBe(200)
}

const side = (k: Kitchen, name: string, always = false) => ({
  kind: 'recipe',
  recipeId: k.recipes[name],
  always
})

/** A main with these sides. */
const main = (
  k: Kitchen,
  name: string,
  cookingMinutes: number,
  sides: Record<string, unknown>[]
) =>
  k.recipe(
    name,
    {
      Fläsk: 400
    },
    {
      cookingMinutes,
      sides
    }
  )

/** The weekday's time rule, about a side when one is named. */
const timeRule = (
  k: Kitchen,
  maxMinutes: number,
  slow?: [
    string,
    number
  ]
) => ({
  rule: 'weekdayTime',
  maxMinutes,
  side: slow
    ? {
        recipeId: k.recipes[slow[0]],
        cookingMinutes: slow[1]
      }
    : undefined
})

type Rule = {
  side?: unknown
}

/** Broken rules, with no `side` and a null one told as the same. */
const shown = (rules: Rule[]) =>
  rules.map((rule) => ({
    ...rule,
    side: rule.side ?? undefined
  }))

async function brokenOn(household: Household, day: number) {
  const { active } = (await household.send('GET', '/api/v1/plans/current')).body
  return shown(active.days[day].brokenRules)
}

backendBehaviour('A side that takes time on a cooking day', '#362', () => {
  scenario(
    'a main of 30 minutes with a side of 45 fits a limit of 45, not one of 40',
    async (household) => {
      const k = await sideTimes(household, 45)
      await main(k, 'Gryta', 30, [
        side(k, 'Mos', true)
      ])
      await k.plan([
        'Gryta'
      ])

      expect(await brokenOn(household, 0)).toEqual([])
      await limitOn(household, k.today, 40)
      expect(await brokenOn(household, 0)).toEqual([
        timeRule(k, 40, [
          'Mos',
          45
        ])
      ])
    }
  )

  scenario(
    'the rule is about the main when it takes longest',
    async (household) => {
      const k = await sideTimes(household, 40)
      await main(k, 'Stek', 90, [
        side(k, 'Gratäng', true)
      ])
      await k.plan([
        'Stek'
      ])

      expect(await brokenOn(household, 0)).toEqual([
        timeRule(k, 40)
      ])
    }
  )

  scenario(
    'the picker lists the rule for a recipe whose sides take too long',
    async (household) => {
      const k = await sideTimes(household, 40)
      await main(k, 'Alltid', 30, [
        side(k, 'Mos', true)
      ])
      await main(k, 'Ett passar', 30, [
        side(k, 'Gratäng'),
        side(k, 'Sallad')
      ])
      await main(k, 'Inget passar', 30, [
        side(k, 'Gratäng'),
        side(k, 'Mos')
      ])
      const id = await k.plan([
        null
      ])

      const answer = await household.send(
        'GET',
        `/api/v1/plans/${id}/days/${k.today}/candidates`
      )

      expect(answer.status).toBe(200)
      const slow = [
        timeRule(k, 40, [
          'Mos',
          45
        ])
      ]
      expect(
        answer.body.map(
          (candidate: { recipeId: string; brokenRules: Rule[] }) => [
            candidate.recipeId,
            shown(candidate.brokenRules)
          ]
        )
      ).toEqual([
        [
          k.recipes['Ett passar'],
          []
        ],
        [
          k.recipes.Alltid,
          slow
        ],
        [
          k.recipes['Inget passar'],
          slow
        ]
      ])

      // Once placed, the day gets the side the picker counted: the quickest.
      const placed = await household.send(
        'PUT',
        `/api/v1/plans/${id}/days/${k.today}/dinner`,
        {
          recipeId: k.recipes['Inget passar']
        }
      )
      expect(placed.status, JSON.stringify(placed.body)).toBe(200)
      expect(shown(placed.body.days[0].brokenRules)).toEqual(slow)
    }
  )

  scenario(
    'a varied side is picked among those that fit, and a slow one the household adds stays',
    async (household) => {
      const k = await sideTimes(household, 40)
      await main(k, 'Gryta', 30, [
        side(k, 'Gratäng'),
        side(k, 'Mos'),
        side(k, 'Sallad')
      ])
      const id = await k.plan([
        'Gryta'
      ])
      const day = `/api/v1/plans/${id}/days/${k.today}`
      const { active } = (await household.send('GET', '/api/v1/plans/current'))
        .body
      expect(active.days[0].dinner.sides).toMatchObject([
        {
          recipeId: k.recipes.Sallad
        }
      ])

      const { always: _, ...mash } = side(k, 'Mos')
      const added = await household.send('PUT', `${day}/sides`, {
        sides: [
          mash
        ]
      })

      expect(added.status, JSON.stringify(added.body)).toBe(200)
      expect(added.body.days[0].dinner.sides).toMatchObject([
        {
          recipeId: k.recipes.Mos
        }
      ])
      expect(shown(added.body.days[0].brokenRules)).toEqual([
        timeRule(k, 40, [
          'Mos',
          45
        ])
      ])
    }
  )

  scenario(
    'the re-roll passes over a recipe with a slow side',
    async (household) => {
      const k = await sideTimes(household, 40)
      await main(k, 'Med mos', 30, [
        side(k, 'Mos', true)
      ])
      await main(k, 'Med sallad', 30, [
        side(k, 'Sallad', true)
      ])
      const id = await k.plan([
        'Med mos'
      ])
      const reroll = `/api/v1/plans/${id}/days/${k.today}/reroll`

      const rolled = await household.send('POST', reroll)
      const again = await household.send('POST', reroll)

      expect(rolled.body.days[0].dinner.recipeId).toBe(k.recipes['Med sallad'])
      expect(again.status).toBe(409)
    }
  )

  scenario(
    'a swap brings the sides along, also one that takes too long there',
    async (household) => {
      const k = await sideTimes(household, 60)
      const tomorrow = plusDays(k.today, 1)
      await main(k, 'Gryta', 30, [
        side(k, 'Mos'),
        side(k, 'Sallad')
      ])
      await main(k, 'Soppa', 30, [])
      const id = await k.plan([
        'Gryta',
        'Soppa'
      ])
      const { always: _, ...mash } = side(k, 'Mos')
      await household.send('PUT', `/api/v1/plans/${id}/days/${k.today}/sides`, {
        sides: [
          mash
        ]
      })
      await limitOn(household, tomorrow, 40)

      const swapped = await household.send('POST', `/api/v1/plans/${id}/swap`, {
        from: k.today,
        to: tomorrow
      })

      expect(swapped.status, JSON.stringify(swapped.body)).toBe(200)
      expect(swapped.body.days[1].dinner.sides).toMatchObject([
        {
          recipeId: k.recipes.Mos
        }
      ])
      expect(shown(swapped.body.days[1].brokenRules)).toEqual([
        timeRule(k, 40, [
          'Mos',
          45
        ])
      ])
    }
  )
})
