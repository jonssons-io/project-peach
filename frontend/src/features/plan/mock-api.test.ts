import { describe, expect, it } from 'vitest'
import { seedRecipes } from '@/features/recipes/mock-api'
import { DEFAULT_SETTINGS } from '@/features/settings/settings'
import type { CurrentPlans, Plan } from './api'
import { addDays, today } from './dates'
import { createPlanMockHandler, generateDays, invalidPeriod } from './mock-api'

const settings = {
  ...DEFAULT_SETTINGS,
  recipeGapDays: 2,
  defaultServings: 3
}

describe('generateDays', () => {
  it('fills every day at the default servings, keeping the recipe gap', () => {
    const days = generateDays(
      {
        firstDay: '2026-12-14',
        lastDay: '2026-12-22'
      },
      {
        recipes: seedRecipes(),
        settings,
        earlier: [],
        random: () => 0
      }
    )
    expect(days).toHaveLength(9)
    // Two ordinary mains (Baconwraps is tagged Fest) and a two-day gap: two
    // days filled, then one empty, and again.
    expect(days.map((d) => d.dinner?.servings ?? null)).toEqual([
      3,
      3,
      null,
      3,
      3,
      null,
      3,
      3,
      null
    ])
    expect(days[3].dinner?.recipeId).toBe(days[0].dinner?.recipeId)
  })

  it('never plans a side recipe as a dinner', () => {
    const recipes = seedRecipes()
    const sides = recipes.filter((r) => r.isSide).map((r) => r.id)
    expect(sides.length).toBeGreaterThan(0)
    const days = generateDays(
      {
        firstDay: '2026-12-14',
        lastDay: '2027-01-24'
      },
      {
        recipes,
        settings: {
          ...settings,
          recipeGapDays: 0
        },
        earlier: [],
        random: Math.random
      }
    )
    expect(days.some((d) => sides.includes(d.dinner?.recipeId ?? ''))).toBe(
      false
    )
  })

  it('leaves a day empty when no recipe passes the gap', () => {
    const days = generateDays(
      {
        firstDay: '2026-12-14',
        lastDay: '2026-12-17'
      },
      {
        recipes: seedRecipes(),
        settings: {
          ...settings,
          recipeGapDays: 14
        },
        earlier: [],
        random: () => 0
      }
    )
    expect(days.map((d) => d.dinner === null)).toEqual([
      false,
      false,
      true,
      true
    ])
  })
})

describe('invalidPeriod', () => {
  it('accepts today to 42 days and refuses the rest', () => {
    const t = '2026-12-08'
    expect(
      invalidPeriod(
        {
          firstDay: t,
          lastDay: addDays(t, 41)
        },
        t
      )
    ).toBeUndefined()
    expect(
      invalidPeriod(
        {
          firstDay: t,
          lastDay: addDays(t, 42)
        },
        t
      )
    ).toMatch('42')
    expect(
      invalidPeriod(
        {
          firstDay: addDays(t, -1),
          lastDay: t
        },
        t
      )
    ).toMatch('before today')
    expect(
      invalidPeriod(
        {
          firstDay: t,
          lastDay: addDays(t, -1)
        },
        t
      )
    ).toMatch('before firstDay')
  })
})

describe('createPlanMockHandler', () => {
  function mock() {
    const handle = createPlanMockHandler({
      recipes: seedRecipes,
      settings: () => settings
    })
    return async (path: string, method = 'GET', body?: unknown) => {
      const response = await handle(
        new Request(`http://localhost${path}`, {
          method,
          body: body === undefined ? undefined : JSON.stringify(body)
        })
      )
      if (!response) throw new Error(`${method} ${path} was not handled`)
      return response
    }
  }

  it('starts a draft and confirms it', async () => {
    const call = mock()
    const period = {
      firstDay: today(),
      lastDay: addDays(today(), 6)
    }

    const started = await call('/api/v1/plans', 'POST', period)
    expect(started.status).toBe(201)
    const draft = (await started.json()) as Plan
    expect(draft.status).toBe('draft')
    expect(draft.days).toHaveLength(7)

    const confirmed = await call(`/api/v1/plans/${draft.id}/confirm`, 'POST')
    expect(((await confirmed.json()) as Plan).status).toBe('active')

    const current = (await (
      await call('/api/v1/plans/current')
    ).json()) as CurrentPlans
    expect(current.draft).toBeNull()
    expect(current.active?.id).toBe(draft.id)
  })

  async function confirmPlan(
    call: ReturnType<typeof mock>,
    firstDay: string,
    lastDay: string,
    keepLaterDinners = true
  ) {
    const started = await call('/api/v1/plans', 'POST', {
      firstDay,
      lastDay,
      keepLaterDinners
    })
    expect(started.status).toBe(201)
    const draft = (await started.json()) as Plan
    const confirmed = await call(`/api/v1/plans/${draft.id}/confirm`, 'POST')
    expect(confirmed.status).toBe(200)
    return (await (await call('/api/v1/plans/current')).json()) as CurrentPlans
  }

  it('merges the next plan into the current one (#85)', async () => {
    const call = mock()
    const first = await confirmPlan(call, today(), addDays(today(), 6))
    const current = await confirmPlan(
      call,
      addDays(today(), 7),
      addDays(today(), 13)
    )
    expect(current.active).toMatchObject({
      id: first.active?.id,
      firstDay: today(),
      lastDay: addDays(today(), 13)
    })
    expect(current.active?.days).toHaveLength(14)
  })

  it('keeps later dinners around an overlapping plan by default (#85)', async () => {
    const call = mock()
    const first = await confirmPlan(call, today(), addDays(today(), 13))
    const later = first.active?.days.slice(9)
    const current = await confirmPlan(
      call,
      addDays(today(), 5),
      addDays(today(), 8)
    )
    expect(current.active?.firstDay).toBe(today())
    expect(current.active?.lastDay).toBe(addDays(today(), 13))
    expect(current.active?.days.slice(9)).toEqual(later)
  })

  it('removes later dinners when they are not kept (#85)', async () => {
    const call = mock()
    await confirmPlan(call, today(), addDays(today(), 13))
    const current = await confirmPlan(
      call,
      addDays(today(), 5),
      addDays(today(), 8),
      false
    )
    expect(current.active?.lastDay).toBe(addDays(today(), 8))
    expect(current.active?.days).toHaveLength(9)
  })

  it('discards a draft', async () => {
    const call = mock()
    const started = await call('/api/v1/plans', 'POST', {
      firstDay: today(),
      lastDay: today()
    })
    const draft = (await started.json()) as Plan
    const discarded = await call(`/api/v1/plans/${draft.id}`, 'DELETE')
    expect(discarded.status).toBe(204)
    const current = (await (
      await call('/api/v1/plans/current')
    ).json()) as CurrentPlans
    expect(current.draft).toBeNull()
  })

  it('passes other requests on', async () => {
    const handle = createPlanMockHandler({
      recipes: seedRecipes
    })
    expect(
      await handle(new Request('http://localhost/api/v1/recipes'))
    ).toBeUndefined()
  })
})
