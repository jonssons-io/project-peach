import { describe, expect, it } from 'vitest'
import { kitchen, type RecipeSpec } from '@/api/contract/kitchen'
import { plusDays, weekdayOf } from '@/api/contract/scenario'
import { mockTarget } from '@/api/contract/targets'

/**
 * What a day keeps when its events change (#379), beyond the contract
 * scenarios (event-keeps-dinner.scenario.ts): the backend's own cases for
 * #373. A household of 3 with the sides Mos (30 minutes), Morötter (25) and
 * Sallad (0), and four mains of 10 minutes, Annan 1 to 4.
 */
const OTHERS = [
  'Annan 1',
  'Annan 2',
  'Annan 3',
  'Annan 4'
]

async function setUp() {
  const household = await mockTarget.household()
  const k = await kitchen(household)
  const { today, recipes } = k
  const tomorrow = plusDays(today, 1)
  const send = async (
    method: string,
    path: string,
    body?: unknown,
    status = 200
  ) => {
    const answer = await household.send(method, `/api/v1${path}`, body)
    expect(answer.status, JSON.stringify(answer.body)).toBe(status)
    return answer.body
  }
  const settings = async (changes: Record<string, unknown>) =>
    send('PUT', '/settings', {
      ...(await send('GET', '/settings')),
      ...changes
    })
  await settings({
    defaultServings: 3,
    alwaysMakeLeftovers: false
  })
  await k.ingredient('Salt')
  const make = (name: string, spec: RecipeSpec = {}) =>
    k.recipe(
      name,
      {
        Salt: 5
      },
      {
        servings: 3,
        ...spec
      }
    )
  for (const [name, cookingMinutes] of [
    [
      'Mos',
      30
    ],
    [
      'Morötter',
      25
    ],
    [
      'Sallad',
      0
    ]
  ] as const) {
    await make(name, {
      isSide: true,
      cookingMinutes
    })
  }
  for (const name of OTHERS) {
    await make(name, {
      cookingMinutes: 10
    })
  }
  let plan = ''
  let status: 'draft' | 'active' = 'draft'
  const day = async (date: string) =>
    (await send('GET', '/plans/current'))[status].days.find(
      (d: { date: string }) => d.date === date
    )
  const dinner = async (date: string) => (await day(date)).dinner
  const nameOf = (id?: string) =>
    Object.keys(recipes).find((name) => recipes[name] === id)
  return {
    ...k,
    tomorrow,
    send,
    settings,
    make,
    day,
    dinner,
    /** Another cooking time for `date`'s weekday. */
    weekday: async (date: string, minutes: number) =>
      settings({
        maxCookingMinutes: {
          ...(await send('GET', '/settings')).maxCookingMinutes,
          [weekdayOf(date)]: minutes
        }
      }),
    start: async (length = 2) => {
      status = 'draft'
      plan = (
        await send(
          'POST',
          '/plans',
          {
            firstDay: today,
            lastDay: plusDays(today, length - 1),
            keepLaterDinners: true
          },
          201
        )
      ).id
    },
    confirm: async () => {
      plan = (await send('POST', `/plans/${plan}/confirm`)).id
      status = 'active'
    },
    put: (date: string, name: string) =>
      send('PUT', `/plans/${plan}/days/${date}/dinner`, {
        recipeId: recipes[name]
      }),
    clear: (date: string) =>
      send('DELETE', `/plans/${plan}/days/${date}/dinner`),
    extra: (date: string, choice: Record<string, unknown>) =>
      send('PUT', `/plans/${plan}/days/${date}/extra`, choice),
    choose: (date: string, sides: Record<string, boolean>) =>
      send('PUT', `/plans/${plan}/days/${date}/sides`, {
        sides: Object.entries(sides).map(([name, leftovers]) => ({
          kind: 'recipe',
          recipeId: recipes[name],
          leftovers
        }))
      }),
    side: (name: string, always: boolean) => ({
      kind: 'recipe',
      recipeId: recipes[name],
      always
    }),
    add: async (date: string, kind: string, fields = {}): Promise<string> =>
      (
        await send(
          'POST',
          '/events',
          {
            date,
            kind,
            note: null,
            ...fields
          },
          201
        )
      ).id,
    change: (id: string, date: string, kind: string, fields = {}) =>
      send('PUT', `/events/${id}`, {
        date,
        kind,
        note: null,
        ...fields
      }),
    remove: (id: string) => send('DELETE', `/events/${id}`),
    eats: async (date: string) => nameOf((await dinner(date))?.recipeId),
    /** The day's sides, each with whether it is eaten as leftovers. */
    sides: async (date: string) =>
      Object.fromEntries(
        (await dinner(date)).sides.map(
          (s: { recipeId: string; leftovers: boolean }) => [
            nameOf(s.recipeId),
            s.leftovers
          ]
        )
      )
  }
}

/** Today cooks Gryta, and tomorrow eats its leftovers. */
async function withLeftovers(
  spec: (home: Awaited<ReturnType<typeof setUp>>) => RecipeSpec = () => ({})
) {
  const home = await setUp()
  await home.start(3)
  await home.make('Gryta', {
    leftoverFriendly: true,
    ...spec(home)
  })
  await home.put(home.today, 'Gryta')
  await home.extra(home.today, {
    use: 'day',
    date: home.tomorrow
  })
  expect((await home.dinner(home.tomorrow)).leftoversOf).toBe(home.today)
  return home
}

describe('an event that changes, in the mock (#379)', () => {
  it('keeps the leftovers day and its sides when either day gets more servings', async () => {
    const home = await withLeftovers((h) => ({
      sides: [
        h.side('Mos', true)
      ]
    }))
    const { today, tomorrow } = home
    const before = await home.day(tomorrow)

    const cooking = await home.add(today, 'moreServings', {
      servings: 6
    })
    expect((await home.dinner(today)).servings).toBe(9)
    expect(await home.day(tomorrow)).toEqual(before)
    const eating = await home.add(tomorrow, 'moreServings', {
      servings: 5
    })

    expect(await home.dinner(tomorrow)).toMatchObject({
      leftoversOf: today,
      servings: 5
    })
    expect(await home.dinner(today)).toMatchObject({
      servings: 11,
      extra: {
        use: 'day',
        servings: 5,
        date: tomorrow
      }
    })
    // The day is still a choice for the extra, as the current one.
    await home.extra(today, {
      use: 'day',
      date: tomorrow
    })
    expect((await home.dinner(tomorrow)).leftoversOf).toBe(today)
    await home.remove(eating)
    await home.remove(cooking)
    expect(await home.day(tomorrow)).toEqual(before)
  })

  it('plans a leftovers day again when an always served side no longer fits', async () => {
    const home = await withLeftovers((h) => ({
      specialTags: [
        'Fest'
      ],
      sides: [
        h.side('Mos', true)
      ]
    }))
    const { today, tomorrow } = home
    const before = await home.day(tomorrow)
    const limit = await home.add(tomorrow, 'limitedTime', {
      maxMinutes: 30
    })
    const special = await home.add(tomorrow, 'special', {
      tag: 'fest'
    })
    expect(await home.day(tomorrow)).toEqual(before)
    await home.remove(special)
    expect(await home.day(tomorrow)).toEqual(before)

    await home.change(limit, tomorrow, 'limitedTime', {
      maxMinutes: 29
    })

    expect(OTHERS).toContain(await home.eats(tomorrow))
    expect(await home.eats(today)).toBe('Gryta')
    expect((await home.dinner(today)).extra.use).toBe('none')
  })

  it('swaps only a varied side that stops fitting', async () => {
    const home = await setUp()
    const { today } = home
    await home.start(1)
    await home.make('Egen', {
      cookingMinutes: 0,
      sides: [
        home.side('Morötter', false),
        home.side('Sallad', false)
      ]
    })
    await home.put(today, 'Egen')
    const slow = {
      Morötter: false
    }
    await home.choose(today, slow)

    const limit = await home.add(today, 'limitedTime', {
      maxMinutes: 25
    })
    expect(await home.sides(today)).toEqual(slow)
    await home.change(limit, today, 'limitedTime', {
      maxMinutes: 24
    })
    expect(await home.eats(today)).toBe('Egen')
    expect(await home.sides(today)).toEqual({
      Sallad: false
    })

    await home.remove(limit)
    await home.choose(today, slow)
    const cold = await home.add(today, 'noCooking')
    expect(await home.sides(today)).toEqual({
      Sallad: false
    })
    // Chosen while the event was there: it stays when another one changes.
    await home.choose(today, slow)
    await home.add(today, 'moreServings', {
      servings: 5
    })
    await home.remove(cold)
    expect(await home.eats(today)).toBe('Egen')
    expect(await home.sides(today)).toEqual(slow)
  })

  it('keeps a dinner over the limit until the limit gets shorter', async () => {
    const home = await setUp()
    const { today } = home
    await home.weekday(today, 30)
    await home.start(1)
    await home.make('Egen', {
      cookingMinutes: 40
    })
    await home.put(today, 'Egen')

    await home.add(today, 'moreServings', {
      servings: 5
    })
    const limit = await home.add(today, 'limitedTime', {
      maxMinutes: 35
    })
    expect(await home.eats(today)).toBe('Egen')
    expect((await home.day(today)).brokenRules[0].rule).toBe('limitedTime')
    await home.change(limit, today, 'limitedTime', {
      maxMinutes: 34
    })
    expect(OTHERS).toContain(await home.eats(today))
  })

  it('judges both days of a moved event', async () => {
    const home = await setUp()
    const { today, tomorrow } = home
    await home.weekday(today, 60)
    await home.start(2)
    await home.make('Egen', {
      cookingMinutes: 40
    })
    await home.make('Långkok', {
      cookingMinutes: 90
    })
    await home.put(tomorrow, 'Egen')
    const limit = await home.add(today, 'limitedTime', {
      maxMinutes: 100
    })
    await home.put(today, 'Långkok')

    await home.change(limit, tomorrow, 'limitedTime', {
      maxMinutes: 45
    })

    expect(await home.eats(today)).not.toBe('Långkok')
    expect(await home.eats(tomorrow)).toBe('Egen')
  })

  it('keeps a dinner with the special day’s tag, and an ordinary one when the day is ordinary again', async () => {
    const home = await setUp()
    const { today } = home
    await home.start(1)
    await home.make('Kräftor', {
      specialTags: [
        'Kräftskiva',
        'Fest'
      ]
    })
    await home.make('Tårta', {
      specialTags: [
        'Fest'
      ]
    })
    await home.put(today, 'Tårta')
    const event = await home.add(today, 'special', {
      tag: 'fest'
    })
    expect(await home.eats(today)).toBe('Tårta')
    await home.change(event, today, 'special', {
      tag: 'Kräftskiva'
    })
    expect(await home.eats(today)).toBe('Kräftor')
    await home.put(today, 'Annan 1')
    await home.remove(event)
    expect(await home.eats(today)).toBe('Annan 1')
  })

  it('leaves leftovers in place when Bara värma is removed', async () => {
    const home = await setUp()
    const { today, tomorrow } = home
    await home.make('Gryta', {
      leftoverFriendly: true
    })
    await home.start(2)
    await home.put(today, 'Gryta')
    const event = await home.add(tomorrow, 'noCooking')
    const before = await home.day(tomorrow)
    expect(before.dinner.leftoversOf).toBe(today)

    await home.remove(event)

    expect(await home.day(tomorrow)).toEqual(before)
    expect((await home.dinner(today)).extra).toEqual({
      use: 'day',
      servings: 3,
      date: tomorrow
    })
  })

  it('keeps ready-made meals, and takes as many boxes as the servings need', async () => {
    const home = await setUp()
    const { today } = home
    await home.make('Lasagne', {
      freezable: true,
      cookingMinutes: 60
    })
    await home.meal('Lasagne', 3)
    await home.meal('Lasagne', 3)
    await home.weekday(today, 5)
    await home.start(1)
    const boxes = async () =>
      (await home.dinner(today))?.fromFreezer.map(
        (b: { mealId: string }) => b.mealId
      )
    const first = await boxes()
    expect(first).toHaveLength(1)

    await home.remove(
      await home.add(today, 'limitedTime', {
        maxMinutes: 30
      })
    )
    expect(await boxes()).toEqual(first)
    const more = await home.add(today, 'moreServings', {
      servings: 5
    })
    expect(await boxes()).toHaveLength(2)
    await home.remove(more)
    expect(await boxes()).toHaveLength(1)
    await home.add(today, 'moreServings', {
      servings: 7
    })
    expect(await home.dinner(today)).toBeNull()
    expect((await home.day(today)).noSuitableOption).not.toBeNull()
  })

  it('keeps a day emptied by hand empty, also after an event that decided it', async () => {
    const home = await setUp()
    const { today, tomorrow } = home
    await home.start(2)
    await home.clear(today)
    await home.remove(
      await home.add(today, 'moreServings', {
        servings: 5
      })
    )
    const event = await home.add(today, 'noDinner')
    await home.confirm()
    await home.remove(event)
    expect(await home.day(today)).toMatchObject({
      dinner: null,
      noSuitableOption: null
    })

    // A day with a dinner is planned again when such an event goes.
    await home.remove(await home.add(tomorrow, 'noDinner'))
    expect(await home.dinner(tomorrow)).not.toBeNull()
  })

  it('plans a day again when its leftovers event goes, and gives the cooking day no new extra', async () => {
    const home = await setUp()
    const { today, tomorrow } = home
    await home.start(2)
    await home.make('Gryta', {
      leftoverFriendly: true
    })
    await home.put(today, 'Gryta')
    await home.settings({
      alwaysMakeLeftovers: true
    })
    const event = await home.add(tomorrow, 'needLeftovers', {
      source: {
        from: 'day',
        date: today
      }
    })
    expect((await home.dinner(tomorrow)).leftoversOf).toBe(today)

    await home.remove(event)

    expect((await home.dinner(tomorrow)).leftoversOf).toBeNull()
    expect((await home.dinner(today)).extra.use).toBe('none')
  })

  it('leaves a draft’s copy of a hand-added dinner a copy', async () => {
    const home = await setUp()
    const { today } = home
    const byHand = (name: string) =>
      home.send('PUT', `/plans/days/${today}/dinner`, {
        recipeId: home.recipes[name]
      })
    await byHand('Annan 1')
    await home.start(2)
    await home.add(today, 'moreServings', {
      servings: 6
    })
    expect(await home.dinner(today)).toMatchObject({
      recipeId: home.recipes['Annan 1'],
      servings: 6
    })

    await byHand('Annan 3')
    await home.confirm()

    expect(await home.eats(today)).toBe('Annan 3')
  })
})
