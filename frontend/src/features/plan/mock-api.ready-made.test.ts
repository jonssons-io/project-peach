import { describe, expect, it } from 'vitest'
import { REC_FLASKFILE, REC_KOTTFARSSAS } from '@/api/mock-ids'
import type { FreezerMeal } from '@/features/freezer/meals-api'
import { seedRecipes } from '@/features/recipes/mock-api'
import { DEFAULT_SETTINGS } from '@/features/settings/settings'
import { generateDays } from './mock-api'

// Ready-made meals as the planner's fallback (#240). The backend does this;
// these test the mock.

const settings = {
  ...DEFAULT_SETTINGS,
  recipeGapDays: 3,
  defaultServings: 3
}
const period = {
  firstDay: '2026-12-14',
  lastDay: '2026-12-22'
}
const box = (
  id: string,
  servings: number,
  addedOn: string,
  extra: Partial<FreezerMeal> = {}
): FreezerMeal => ({
  id,
  recipeId: REC_KOTTFARSSAS,
  servings,
  addedOn,
  plannedFor: null,
  plannedFrom: null,
  ...extra
})
const options = {
  recipes: seedRecipes(),
  settings,
  earlier: [],
  random: () => 0
}

describe('generateDays: ready-made meals as a fallback (#240)', () => {
  it('uses boxes on the days no recipe fits, oldest first, each box once', () => {
    const days = generateDays(period, {
      ...options,
      meals: [
        box('b-new', 3, '2026-12-01'),
        box('b-old', 3, '2026-11-01')
      ]
    })
    // The recipe gap leaves every third day without a recipe.
    const freezer = days.filter((d) => d.dinner?.fromFreezer.length)
    expect(freezer.map((d) => d.date)).toEqual([
      '2026-12-16',
      '2026-12-19'
    ])
    expect(freezer[0].dinner?.fromFreezer.map((p) => p.mealId)).toEqual([
      'b-old'
    ])
    expect(freezer[1].dinner?.fromFreezer.map((p) => p.mealId)).toEqual([
      'b-new'
    ])
    expect(freezer[0].dinner?.servings).toBe(3)
    expect(freezer[0].dinner?.leftoversOf).toBeNull()
    // The third gap has no box left.
    expect(days[8].dinner).toBeNull()
  })

  it('takes several boxes of one recipe when one is too small, and skips boxes that are not free', () => {
    const days = generateDays(period, {
      ...options,
      meals: [
        box('small-1', 2, '2026-11-01'),
        box('small-2', 2, '2026-11-02'),
        box('planned', 9, '2026-11-03', {
          plannedFrom: '2026-12-30'
        })
      ]
    })
    const freezer = days.find((d) => d.dinner?.fromFreezer.length)
    expect(freezer?.dinner?.fromFreezer.map((p) => p.mealId)).toEqual([
      'small-1',
      'small-2'
    ])
    expect(freezer?.dinner?.servings).toBe(4)
  })

  it('leaves the day empty when no recipe’s boxes cover the servings', () => {
    const days = generateDays(period, {
      ...options,
      meals: [
        box('small', 2, '2026-11-01')
      ]
    })
    expect(days.some((d) => d.dinner?.fromFreezer.length)).toBe(false)
  })

  it('never uses boxes a Rester condition has reserved', () => {
    const days = generateDays(period, {
      ...options,
      events: [
        {
          id: 'e1',
          date: '2026-12-17',
          note: null,
          kind: 'needLeftovers',
          source: {
            from: 'freezer',
            mealIds: [
              'taken'
            ]
          }
        }
      ],
      meals: [
        box('taken', 3, '2026-11-01')
      ]
    })
    const freezer = days.filter((d) => d.dinner?.fromFreezer.length)
    expect(freezer.map((d) => d.date)).toEqual([
      '2026-12-17'
    ])
  })

  it('keeps the chosen boxes, but not on a re-rolled day', () => {
    const meals = [
      box('b1', 3, '2026-11-01'),
      box('b2', 3, '2026-11-02')
    ]
    const first = generateDays(period, {
      ...options,
      meals
    })
    const keep = new Map(
      first.map((d) => [
        d.date,
        d.dinner?.fromFreezer.length
          ? {
              mealIds: d.dinner.fromFreezer.map((p) => p.mealId)
            }
          : (d.dinner?.recipeId ?? d.noSuitableOption)
      ])
    )
    const again = generateDays(period, {
      ...options,
      meals,
      keep
    })
    expect(
      again.map((d) => d.dinner?.fromFreezer.map((p) => p.mealId))
    ).toEqual(first.map((d) => d.dinner?.fromFreezer.map((p) => p.mealId)))
    // Re-rolling the first freezer day gives it a recipe or leaves it
    // empty, never boxes again.
    const date = '2026-12-16'
    keep.delete(date)
    const rerolled = generateDays(period, {
      ...options,
      meals,
      keep,
      exclude: new Map([
        [
          date,
          REC_KOTTFARSSAS
        ]
      ])
    })
    expect(
      rerolled.find((d) => d.date === date)?.dinner?.fromFreezer ?? []
    ).toHaveLength(0)
  })

  it('lets a re-rolled day take another recipe’s boxes, never the same ones', () => {
    const other = (id: string, addedOn: string): FreezerMeal => ({
      ...box(id, 3, addedOn),
      recipeId: REC_FLASKFILE
    })
    const meals = [
      box('k1', 3, '2026-11-01'),
      other('f1', '2026-11-05')
    ]
    const date = '2026-12-16'
    const rerolled = generateDays(period, {
      ...options,
      meals,
      exclude: new Map([
        [
          date,
          REC_KOTTFARSSAS
        ]
      ]),
      refreeze: new Set([
        date
      ]),
      keep: new Map([
        [
          '2026-12-14',
          null
        ]
      ])
    })
    const day = rerolled.find((d) => d.date === date)
    if (day?.dinner?.fromFreezer.length) {
      expect(day.dinner.fromFreezer.map((p) => p.mealId)).toEqual([
        'f1'
      ])
    }
  })
})
