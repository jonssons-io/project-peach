import { describe, expect, it } from 'vitest'
import { REC_FLASKFILE, REC_KOTTFARSSAS } from '@/api/mock-ids'
import { seedRecipes } from '@/features/recipes/mock-api'
import { DEFAULT_SETTINGS } from '@/features/settings/settings'
import type { Plan, PlanDay } from './api'
import { addDays, today } from './dates'
import { createPlanMockHandler } from './mock-api'
import type { SlotCandidate } from './slot-picker-api'

const base = 'http://api.test/api/v1'
const json = (method: string, body?: unknown) => ({
  method,
  headers: {
    'Content-Type': 'application/json'
  },
  body: body === undefined ? undefined : JSON.stringify(body)
})

function setUp(recipeGapDays = 0) {
  const handle = createPlanMockHandler({
    recipes: seedRecipes,
    settings: () => ({
      ...DEFAULT_SETTINGS,
      recipeGapDays
    })
  })
  const send = async (path: string, method = 'GET', body?: unknown) => {
    const response = await handle(
      new Request(`${base}${path}`, json(method, body))
    )
    if (!response) throw new Error(`not answered: ${path}`)
    return response
  }
  return {
    send
  }
}

describe('day-level endpoints, assumed contract (#135, #136)', () => {
  it('lists days from the confirmed plan and from hand-added dinners alike', async () => {
    const { send } = setUp()
    const first = today()
    const party = addDays(first, 90)
    const created = (await (
      await send('/plans', 'POST', {
        firstDay: first,
        lastDay: addDays(first, 2)
      })
    ).json()) as Plan
    await send(`/plans/${created.id}/confirm`, 'POST')

    const put = await send(`/plans/days/${party}/dinner`, 'PUT', {
      recipeId: REC_KOTTFARSSAS
    })
    expect(put.status).toBe(200)
    expect(((await put.json()) as PlanDay).dinner?.recipeId).toBe(
      REC_KOTTFARSSAS
    )

    const all = (await (
      await send(`/plans/days?from=${first}&to=${party}`)
    ).json()) as PlanDay[]
    expect(all.map((d) => d.date)).toEqual([
      first,
      addDays(first, 1),
      addDays(first, 2),
      party
    ])
    expect(all[3].dinner?.recipeId).toBe(REC_KOTTFARSSAS)
    // The range limits what is listed.
    const month = (await (
      await send(`/plans/days?from=${addDays(first, 60)}&to=${party}`)
    ).json()) as PlanDay[]
    expect(month.map((d) => d.date)).toEqual([
      party
    ])
  })

  it('changes and removes a hand-added dinner, and the day is gone after', async () => {
    const { send } = setUp()
    const date = addDays(today(), 30)
    await send(`/plans/days/${date}/dinner`, 'PUT', {
      recipeId: REC_KOTTFARSSAS
    })
    await send(`/plans/days/${date}/dinner`, 'PUT', {
      recipeId: REC_FLASKFILE
    })
    const range = `/plans/days?from=${date}&to=${date}`
    const changed = (await (await send(range)).json()) as PlanDay[]
    expect(changed.map((d) => d.dinner?.recipeId)).toEqual([
      REC_FLASKFILE
    ])
    const removed = await send(`/plans/days/${date}/dinner`, 'DELETE')
    expect(removed.status).toBe(200)
    expect(await removed.json()).toEqual({
      unusedBought: null
    })
    expect(await (await send(range)).json()).toEqual([])
  })

  it('refuses a past day, a side recipe and a bad range with 422', async () => {
    const { send } = setUp()
    const yesterday = addDays(today(), -1)
    expect(
      (
        await send(`/plans/days/${yesterday}/dinner`, 'PUT', {
          recipeId: REC_KOTTFARSSAS
        })
      ).status
    ).toBe(422)
    expect(
      (await send(`/plans/days/${yesterday}/dinner`, 'DELETE')).status
    ).toBe(422)
    expect(
      (
        await send(`/plans/days/${addDays(today(), 5)}/dinner`, 'PUT', {
          recipeId: 'not-a-recipe'
        })
      ).status
    ).toBe(422)
    expect(
      (await send(`/plans/days?from=${today()}&to=${addDays(today(), 100)}`))
        .status
    ).toBe(422)
    expect(
      (await send(`/plans/days?from=${today()}&to=${addDays(today(), -1)}`))
        .status
    ).toBe(422)
  })

  it('gives the candidates of a day outside any plan, looking at the days around it', async () => {
    const { send } = setUp()
    const date = addDays(today(), 30)
    await send(`/plans/days/${addDays(date, 1)}/dinner`, 'PUT', {
      recipeId: REC_KOTTFARSSAS
    })
    const candidates = (await (
      await send(`/plans/days/${date}/candidates`)
    ).json()) as SlotCandidate[]
    const sauce = candidates.find((c) => c.recipeId === REC_KOTTFARSSAS)
    expect(candidates.length).toBeGreaterThan(1)
    // The same recipe the next day is a gap broken (recipeGap) when the
    // household's gap is longer than 0 days.
    expect(sauce).toBeDefined()
  })

  it('edits a day of the confirmed plan with the same endpoints', async () => {
    const { send } = setUp()
    const first = addDays(today(), 1)
    const created = (await (
      await send('/plans', 'POST', {
        firstDay: first,
        lastDay: addDays(first, 2)
      })
    ).json()) as Plan
    await send(`/plans/${created.id}/confirm`, 'POST')
    const put = await send(`/plans/days/${first}/dinner`, 'PUT', {
      recipeId: REC_FLASKFILE
    })
    expect(((await put.json()) as PlanDay).dinner?.recipeId).toBe(REC_FLASKFILE)
    const removed = await send(`/plans/days/${first}/dinner`, 'DELETE')
    expect(removed.status).toBe(200)
    expect(await removed.json()).toEqual({
      unusedBought: null
    })
    const current = (await (await send('/plans/current')).json()) as {
      active: Plan
    }
    // The day stays, without a dinner.
    expect(current.active.days.find((d) => d.date === first)?.dinner).toBeNull()
  })

  it('keeps hand-added dinners outside a new plan, and replaces those inside it', async () => {
    const { send } = setUp()
    const first = addDays(today(), 1)
    const inside = addDays(first, 2)
    const outside = addDays(first, 20)
    for (const date of [
      inside,
      outside
    ]) {
      await send(`/plans/days/${date}/dinner`, 'PUT', {
        recipeId: REC_KOTTFARSSAS
      })
    }
    const draft = (await (
      await send('/plans', 'POST', {
        firstDay: first,
        lastDay: addDays(first, 3)
      })
    ).json()) as Plan
    await send(`/plans/${draft.id}/confirm`, 'POST')
    const dates = (
      (await (
        await send(`/plans/days?from=${first}&to=${outside}`)
      ).json()) as PlanDay[]
    ).map((d) => d.date)
    expect(dates).toContain(outside)
    expect(dates.filter((d) => d === inside).length).toBe(1)
  })

  it('plans around the hand-added dinners of a new period when they are kept', async () => {
    const { send } = setUp(7)
    const first = addDays(today(), 1)
    const handDate = addDays(first, 2)
    await send(`/plans/days/${handDate}/dinner`, 'PUT', {
      recipeId: REC_KOTTFARSSAS
    })
    const kept = (await (
      await send('/plans', 'POST', {
        firstDay: first,
        lastDay: addDays(first, 5),
        keepLaterDinners: true,
        keepHandAddedDinners: true
      })
    ).json()) as Plan & {
      keepHandAddedDinners: boolean
    }
    expect(kept.keepHandAddedDinners).toBe(true)
    expect(kept.days.find((d) => d.date === handDate)?.dinner?.recipeId).toBe(
      REC_KOTTFARSSAS
    )
    // The planner doesn't put the same recipe next to it (the gap rule).
    const around = kept.days.filter(
      (d) => d.date !== handDate && d.dinner?.recipeId === REC_KOTTFARSSAS
    )
    expect(around).toEqual([])

    const replaced = (await (
      await send('/plans', 'POST', {
        firstDay: first,
        lastDay: addDays(first, 5),
        keepLaterDinners: true,
        keepHandAddedDinners: false
      })
    ).json()) as Plan & {
      keepHandAddedDinners: boolean
    }
    expect(replaced.keepHandAddedDinners).toBe(false)
  })

  describe('confirming a draft that kept hand-added dinners', () => {
    async function start(keepHandAddedDinners: boolean) {
      const { send } = setUp()
      const first = addDays(today(), 1)
      const handDate = addDays(first, 2)
      await send(`/plans/days/${handDate}/dinner`, 'PUT', {
        recipeId: REC_KOTTFARSSAS
      })
      const draft = (await (
        await send('/plans', 'POST', {
          firstDay: first,
          lastDay: addDays(first, 5),
          keepHandAddedDinners
        })
      ).json()) as Plan
      const dayOf = async () =>
        (
          (await (
            await send(`/plans/days?from=${handDate}&to=${handDate}`)
          ).json()) as PlanDay[]
        )[0]
      return {
        send,
        draft,
        handDate,
        dayOf
      }
    }

    it('has the hand-added dinner as it is when the copy is untouched, with no extra', async () => {
      const { send, draft, handDate, dayOf } = await start(true)
      const copy = draft.days.find((d) => d.date === handDate)
      expect(copy?.dinner?.recipeId).toBe(REC_KOTTFARSSAS)
      expect(copy?.dinner?.extra?.use ?? 'none').toBe('none')
      // The hand-added day changes meanwhile; the untouched copy follows it.
      await send(`/plans/days/${handDate}/dinner`, 'PUT', {
        recipeId: REC_FLASKFILE
      })
      await send(`/plans/${draft.id}/confirm`, 'POST')
      expect((await dayOf()).dinner?.recipeId).toBe(REC_FLASKFILE)
    })

    it('lets the draft win when its copy was edited', async () => {
      const { send, draft, handDate, dayOf } = await start(true)
      await send(`/plans/${draft.id}/days/${handDate}/dinner`, 'PUT', {
        recipeId: REC_FLASKFILE
      })
      await send(`/plans/days/${handDate}/dinner`, 'PUT', {
        recipeId: REC_KOTTFARSSAS
      })
      await send(`/plans/${draft.id}/confirm`, 'POST')
      expect((await dayOf()).dinner?.recipeId).toBe(REC_FLASKFILE)
    })

    it('makes an empty day of an untouched copy whose hand-added day went away', async () => {
      const { send, draft, handDate, dayOf } = await start(true)
      await send(`/plans/days/${handDate}/dinner`, 'DELETE')
      await send(`/plans/${draft.id}/confirm`, 'POST')
      expect((await dayOf()).dinner).toBeNull()
    })

    it('deletes the hand-added dinners in the period when they are replaced', async () => {
      const { send, draft, handDate, dayOf } = await start(false)
      const proposed = draft.days.find((d) => d.date === handDate)
      await send(`/plans/${draft.id}/confirm`, 'POST')
      expect((await dayOf()).dinner?.recipeId).toBe(proposed?.dinner?.recipeId)
    })
  })
})
