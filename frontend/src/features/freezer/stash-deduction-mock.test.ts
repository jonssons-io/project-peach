import { describe, expect, it } from 'vitest'
import {
  ING_FLASKFILE,
  ING_TORTILLA,
  REC_FLASKFILE,
  REC_WRAPS
} from '@/api/mock-ids'
import { seedData } from '@/features/ingredients/mock-api'
import type { CurrentPlans, Plan } from '@/features/plan/api'
import { addDays, today } from '@/features/plan/dates'
import { createPlanMockHandler } from '@/features/plan/mock-api'
import { seedRecipes } from '@/features/recipes/mock-api'
import type { FreezerPack, FreezerPackGroup } from './api'
import { createFreezerMockHandler } from './mock-api'

// What confirming a plan does to the freezer lists (#20, #277): the active
// plan holds its packs out of the stash, and a day change gives them back.
describe('the freezer mock with a plan holding packs (#277)', () => {
  const setup = () => {
    const packs: FreezerPack[] = [
      {
        id: 'f600',
        ingredientId: ING_FLASKFILE,
        size: 600,
        addedOn: '2026-11-01',
        heldAmount: 0
      },
      {
        id: 'f500',
        ingredientId: ING_FLASKFILE,
        size: 500,
        addedOn: '2026-11-02',
        heldAmount: 0
      }
    ]
    const ingredients = () => seedData().ingredients
    const plans = createPlanMockHandler({
      recipes: seedRecipes,
      ingredients,
      packs: () => packs
    })
    const freezer = createFreezerMockHandler(ingredients, packs, () =>
      plans.heldPacks()
    )
    const send = async (
      handle: (request: Request) => Promise<Response | undefined>,
      path: string,
      method = 'GET',
      body?: unknown
    ) => {
      const response = await handle(
        new Request(`http://localhost${path}`, {
          method,
          body: body === undefined ? undefined : JSON.stringify(body)
        })
      )
      if (!response) throw new Error(`${method} ${path} was not handled`)
      return response
    }
    const list = async () =>
      (
        (await (
          await send(freezer, '/api/v1/freezer-packs')
        ).json()) as FreezerPackGroup[]
      ).flatMap((group) => group.packs)
    const plan = async (method: string, path: string, body?: unknown) =>
      (await (await send(plans, path, method, body)).json()) as Plan
    return {
      list,
      freezer,
      plans,
      send,
      plan
    }
  }

  const draftWithFlaskfile = async (s: ReturnType<typeof setup>) => {
    const draft = await s.plan('POST', '/api/v1/plans', {
      firstDay: today(),
      lastDay: addDays(today(), 1)
    })
    await s.plan('PUT', `/api/v1/plans/${draft.id}/days/${today()}/dinner`, {
      recipeId: REC_FLASKFILE
    })
    return draft
  }

  it('hides a whole pack the confirmed plan holds, and gives it back', async () => {
    const s = setup()
    expect(await s.list()).toHaveLength(2)
    const draft = await draftWithFlaskfile(s)
    // A draft deducts nothing.
    expect(await s.list()).toHaveLength(2)

    const active = await s.plan('POST', `/api/v1/plans/${draft.id}/confirm`)
    const held = active.days[0].dinner?.packs ?? []
    expect(held.length).toBeGreaterThan(0)
    expect(held.every((pack) => pack.deducted)).toBe(true)
    // The other day's random dinner may hold packs too.
    const heldIds = active.days.flatMap((day) =>
      (day.dinner?.packs ?? []).map((pack) => pack.packId)
    )
    // The held packs are gone from the list; the others are untouched.
    expect((await s.list()).map((pack) => pack.id).sort()).toEqual(
      [
        'f500',
        'f600'
      ].filter((id) => !heldIds.includes(id))
    )

    // A day that lets go of its dinner gives the packs back (unless another
    // day's random dinner now holds them).
    const cleared = await s.plan(
      'DELETE',
      `/api/v1/plans/${active.id}/days/${today()}/dinner`
    )
    const stillHeld = cleared.days.flatMap((day) =>
      (day.dinner?.packs ?? []).map((pack) => pack.packId)
    )
    expect(cleared.days[0].dinner?.packs ?? []).toEqual([])
    expect((await s.list()).map((pack) => pack.id).sort()).toEqual(
      [
        'f500',
        'f600'
      ].filter((id) => !stillHeld.includes(id))
    )
  })

  it('answers PUT with what is left and DELETE removes the plan’s hold', async () => {
    const s = setup()
    const draft = await draftWithFlaskfile(s)
    const active = await s.plan('POST', `/api/v1/plans/${draft.id}/confirm`)
    const dinner = active.days[0].dinner
    const heldPack = dinner?.packs[0]
    if (!heldPack) throw new Error('the dinner holds no pack')

    // Delete the held pack: the day takes other stock, never the removed one.
    const response = await s.send(
      s.freezer,
      `/api/v1/freezer-packs/${heldPack.packId}`,
      'DELETE'
    )
    expect(response.status).toBe(204)
    const { active: after } = (await (
      await s.send(s.plans, '/api/v1/plans/current')
    ).json()) as CurrentPlans
    expect(
      after?.days[0].dinner?.packs.some((p) => p.packId === heldPack.packId)
    ).toBe(false)
  })

  it('reports heldAmount 0 for packs no plan holds', async () => {
    const s = setup()
    expect((await s.list()).map((pack) => pack.heldAmount)).toEqual([
      0,
      0
    ])
  })

  it('shows a partly held loose pack with what is left and heldAmount', async () => {
    const s = setup()
    await s.send(s.freezer, '/api/v1/freezer-packs', 'POST', {
      ingredientId: ING_TORTILLA,
      size: 12
    })
    const before = (await s.list()).find((p) => p.ingredientId === ING_TORTILLA)
    expect(before).toMatchObject({
      size: 12,
      heldAmount: 0
    })
    const draft = await s.plan('POST', '/api/v1/plans', {
      firstDay: today(),
      lastDay: addDays(today(), 1)
    })
    await s.plan('PUT', `/api/v1/plans/${draft.id}/days/${today()}/dinner`, {
      recipeId: REC_WRAPS
    })
    await s.plan('POST', `/api/v1/plans/${draft.id}/confirm`)
    const after = (await s.list()).find((p) => p.ingredientId === ING_TORTILLA)
    expect(after?.heldAmount).toBeGreaterThan(0)
    // What is left plus what the plan holds is the pack as added.
    expect((after?.size ?? 0) + (after?.heldAmount ?? 0)).toBe(12)

    // Editing sets what is left; the day keeps what it took.
    const edited = (await (
      await s.send(s.freezer, `/api/v1/freezer-packs/${before?.id}`, 'PUT', {
        ingredientId: ING_TORTILLA,
        size: 3
      })
    ).json()) as FreezerPack
    expect(edited).toMatchObject({
      size: 3,
      heldAmount: after?.heldAmount
    })
  })
})
