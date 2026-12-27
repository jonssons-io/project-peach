// What the contract scenarios can't check on both adapters: the planner's own
// picks on days that eat leftovers or ready-made meals (#341).
import { describe, expect, it } from 'vitest'
import type { FreezerMeal } from '@/features/freezer/meals-api'
import type { PreferredSide, Recipe } from '@/features/recipes/api'
import { seedRecipes } from '@/features/recipes/mock-api'
import {
  DEFAULT_SETTINGS,
  type HouseholdSettings
} from '@/features/settings/settings'
import type { PlanDay } from '../api'
import { generateDays, rankCandidates } from '../mock-api'

// Monday to Wednesday.
const period = {
  firstDay: '2026-12-14',
  lastDay: '2026-12-16'
}
const settings: HouseholdSettings = {
  ...DEFAULT_SETTINGS,
  alwaysMakeLeftovers: true,
  recipeGapDays: 0,
  proteinGapDays: 0,
  proteinFamilyGapDays: 0,
  maxCookingMinutes: {
    ...DEFAULT_SETTINGS.maxCookingMinutes,
    monday: null,
    tuesday: 20,
    wednesday: null
  }
}
const recipe = (id: string, extra: Partial<Recipe>): Recipe => ({
  ...seedRecipes()[0],
  id,
  name: id,
  lines: [],
  sides: [],
  mainProteinIngredientId: null,
  leftoverFriendly: false,
  freezable: false,
  ...extra
})
const side = (recipeId: string, always: boolean): PreferredSide => ({
  kind: 'recipe',
  recipeId,
  always,
  servings: null
})
const slow = recipe('slow', {
  isSide: true,
  cookingMinutes: 45
})
const quick = recipe('quick', {
  isSide: true,
  cookingMinutes: 10
})
const main = (...sides: PreferredSide[]) =>
  recipe('main', {
    leftoverFriendly: true,
    sides
  })
const generate = (
  recipes: Recipe[],
  options: Partial<Parameters<typeof generateDays>[1]> = {}
) =>
  generateDays(period, {
    recipes,
    settings,
    earlier: [],
    random: () => 0,
    ...options
  })
const sidesOf = (day: PlanDay) =>
  day.dinner?.sides.map((s) => s.kind === 'recipe' && s.recipeId)

describe('sides on days that eat leftovers', () => {
  it('has no leftovers on a day where a side it must make takes too long', () => {
    const eats = (recipes: Recipe[]) =>
      generate(recipes).find((d) => d.dinner?.leftoversOf)?.date
    expect(
      eats([
        main(side('quick', true)),
        quick
      ])
    ).toBe('2026-12-15')
    // Tuesday has 20 minutes, so Wednesday eats them.
    expect(
      eats([
        main(side('slow', true)),
        slow
      ])
    ).toBe('2026-12-16')
    // A leftover-friendly side isn't made again.
    expect(
      eats([
        main(side('slow', true)),
        {
          ...slow,
          leftoverFriendly: true
        }
      ])
    ).toBe('2026-12-15')
  })

  it('picks a varied side anew among those that fit', () => {
    const [monday, tuesday] = generate([
      main(side('slow', false), side('quick', false)),
      slow,
      quick
    ])
    expect(sidesOf(monday)).toEqual([
      'slow'
    ])
    expect(tuesday.dinner?.leftoversOf).toBe('2026-12-14')
    expect(sidesOf(tuesday)).toEqual([
      'quick'
    ])
  })

  it('leaves slow sides out of ready-made meals the planner chose, not of an event’s', () => {
    const meal: FreezerMeal = {
      id: 'box',
      recipeId: 'main',
      servings: 4,
      addedOn: '2026-12-01',
      plannedFor: null,
      plannedFrom: null
    }
    // Every main takes too long for Tuesday.
    const recipes = [
      {
        ...main(side('slow', true), side('quick', true)),
        cookingMinutes: 60,
        leftoverFriendly: false
      },
      slow,
      quick
    ]
    const planner = generate(recipes, {
      meals: [
        meal
      ]
    })[1]
    expect(planner.dinner?.fromFreezer).toHaveLength(1)
    expect(sidesOf(planner)).toEqual([
      'quick'
    ])
    expect(planner.brokenRules).toEqual([])

    const chosen = generate(recipes, {
      meals: [
        meal
      ],
      events: [
        {
          id: 'e1',
          date: '2026-12-15',
          kind: 'needLeftovers',
          source: {
            from: 'freezer',
            mealIds: [
              'box'
            ]
          },
          note: null
        }
      ]
    })[1]
    expect(sidesOf(chosen)).toEqual([
      'slow',
      'quick'
    ])
    expect(chosen.brokenRules).toEqual([
      {
        rule: 'weekdayTime',
        maxMinutes: 20,
        side: {
          recipeId: 'slow',
          cookingMinutes: 45
        }
      }
    ])
  })
})

describe('sides on cooking days (#362)', () => {
  // Tuesday, the day with a limit of 20 minutes.
  const tuesday = (
    recipes: Recipe[],
    options: Partial<Parameters<typeof generateDays>[1]> = {}
  ) =>
    generate(recipes, {
      settings: {
        ...settings,
        alwaysMakeLeftovers: false
      },
      ...options
    })[1]
  const cooks = (cookingMinutes: number, ...sides: PreferredSide[]) => ({
    ...main(...sides),
    cookingMinutes
  })
  const kept = {
    keep: new Map([
      [
        '2026-12-15',
        'main'
      ]
    ])
  }

  it('never plans a recipe whose sides take too long, and says it is the time', () => {
    for (const recipes of [
      [
        cooks(10, side('slow', true)),
        slow
      ],
      [
        cooks(10, side('slow', false)),
        slow
      ]
    ]) {
      const day = tuesday(recipes)
      expect(day.dinner).toBeNull()
      // About the day, so no side is named.
      expect(day.noSuitableOption?.reasons).toEqual([
        {
          rule: 'weekdayTime',
          maxMinutes: 20
        }
      ])
    }
  })

  it('counts the longest time and never the sum', () => {
    const day = tuesday([
      cooks(15, side('quick', true)),
      quick
    ])
    expect(day.dinner?.recipeId).toBe('main')
    expect(day.brokenRules).toEqual([])
  })

  it('picks a varied side that fits', () => {
    expect(
      sidesOf(
        tuesday([
          cooks(10, side('slow', false), side('quick', false)),
          slow,
          quick
        ])
      )
    ).toEqual([
      'quick'
    ])
  })

  it('gives a placed recipe the quickest varied side when none fits, as the picker says', () => {
    const slower = {
      ...slow,
      id: 'slower',
      cookingMinutes: 60
    }
    const recipes = [
      cooks(10, side('slower', false), side('slow', false)),
      slower,
      slow
    ]
    const rules = [
      {
        rule: 'weekdayTime',
        maxMinutes: 20,
        side: {
          recipeId: 'slow',
          cookingMinutes: 45
        }
      }
    ]
    const day = tuesday(recipes, kept)
    expect(sidesOf(day)).toEqual([
      'slow'
    ])
    expect(day.brokenRules).toEqual(rules)
    expect(
      rankCandidates([], '2026-12-15', {
        recipes,
        settings,
        earlier: []
      })[0].brokenRules
    ).toEqual(rules)
  })

  it('names no side when the main takes as long', () => {
    expect(
      tuesday(
        [
          cooks(45, side('slow', true)),
          slow
        ],
        kept
      ).brokenRules
    ).toEqual([
      {
        rule: 'weekdayTime',
        maxMinutes: 20
      }
    ])
  })
})
