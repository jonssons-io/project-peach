import { describe, expect, it } from 'vitest'
import {
  FAM_CHICKEN,
  FAM_PORK,
  ING_BACON,
  ING_KOTLETT,
  ING_KYCKLING,
  REC_ROSTAD_BROCCOLI
} from '@/api/mock-ids'
import type { Ingredient, ProteinFamily } from '@/features/ingredients/api'
import type { Recipe } from '@/features/recipes/api'
import { seedRecipes } from '@/features/recipes/mock-api'
import {
  DEFAULT_SETTINGS,
  type HouseholdSettings
} from '@/features/settings/settings'
import { tk } from '@/test/tk'
import type { PlanDay, SlotRule } from './api'
import type { PlanEvent } from './events-api'
import { generateDays } from './mock-api'
import {
  candidateRuleLabel,
  noSuitableOptionLines,
  slotRuleLabel
} from './slot-rules'

const families: ProteinFamily[] = [
  {
    id: FAM_PORK,
    name: 'Fläsk',
    emoji: '🐷'
  } as ProteinFamily,
  {
    id: FAM_CHICKEN,
    name: 'Kyckling',
    emoji: '🐔'
  } as ProteinFamily
]

const protein = (id: string, name: string, familyId: string): Ingredient => ({
  unused: null,
  id,
  name,
  storeCategoryId: 'cat',
  baseUnit: 'g',
  fresh: false,
  canBeFrozen: false,
  freezerMode: null,
  thawDaysAhead: null,
  isProtein: true,
  proteinFamilyId: familyId
})

const ingredients: Ingredient[] = [
  protein(ING_BACON, 'Bacon', FAM_PORK),
  protein(ING_KOTLETT, 'Kotlett', FAM_PORK),
  protein(ING_KYCKLING, 'Kycklingfilé', FAM_CHICKEN)
]

function recipe(
  id: string,
  cookingMinutes: number,
  proteinId: string | null,
  specialTags: string[] = []
): Recipe {
  return {
    unused: false,
    id,
    name: id,
    servings: 4,
    cookingMinutes,
    lines: proteinId
      ? [
          {
            ingredientId: proteinId,
            amount: 100
          }
        ]
      : [],
    instructions: '',
    sourceUrl: null,
    leftoverFriendly: false,
    freezable: false,
    isSide: false,
    favourite: false,
    sides: [],
    specialTags,
    mainProteinIngredientId: proteinId,
    emoji: null
  } as Recipe
}

// No gaps unless a test sets them.
const settings: HouseholdSettings = {
  ...DEFAULT_SETTINGS,
  proteinGapDays: 0,
  proteinFamilyGapDays: 0,
  recipeGapDays: 0
}

// Mon 14 Dec 2026 onwards.
const generate = (
  recipes: Recipe[],
  options: {
    lastDay?: string
    settings?: Partial<HouseholdSettings>
    earlier?: PlanDay[]
    events?: PlanEvent[]
  } = {}
) =>
  generateDays(
    {
      firstDay: '2026-12-14',
      lastDay: options.lastDay ?? '2026-12-14'
    },
    {
      recipes,
      ingredients,
      settings: {
        ...settings,
        ...options.settings
      },
      earlier: options.earlier ?? [],
      events: options.events,
      random: () => 0
    }
  )

const day = (date: string, recipeId: string): PlanDay => ({
  date,
  dinner: {
    recipeId,
    recipeName: 'Recept',
    servings: 4,
    leftoversOf: null,
    fromFreezer: [],
    packs: [],
    sides: [],
    extra: null
  },
  noSuitableOption: null,
  brokenRules: [],
  swapDates: []
})

describe('the slot-emptying rules', () => {
  it('respects the weekday’s longest cooking time', () => {
    const days = generate(
      [
        recipe('slow', 60, null)
      ],
      {
        lastDay: '2026-12-15',
        settings: {
          maxCookingMinutes: {
            ...settings.maxCookingMinutes,
            monday: 30
          }
        }
      }
    )
    expect(days[0]).toMatchObject({
      dinner: null,
      noSuitableOption: {
        reasons: [
          {
            rule: 'weekdayTime',
            maxMinutes: 30
          }
        ]
      }
    })
    // Tuesday has no limit.
    expect(days[1].dinner?.recipeId).toBe('slow')
    expect(days[1].noSuitableOption).toBeNull()
  })

  it('keeps the exact-protein gap and names the protein', () => {
    const days = generate(
      [
        recipe('bacon', 20, ING_BACON)
      ],
      {
        lastDay: '2026-12-15',
        settings: {
          proteinGapDays: 3
        }
      }
    )
    expect(days[1].noSuitableOption?.reasons).toEqual([
      {
        rule: 'proteinGap',
        ingredientIds: [
          ING_BACON
        ]
      }
    ])
  })

  it('keeps the protein-family gap across different proteins', () => {
    const days = generate(
      [
        recipe('bacon', 20, ING_BACON),
        recipe('kotlett', 20, ING_KOTLETT)
      ],
      {
        lastDay: '2026-12-15',
        settings: {
          proteinFamilyGapDays: 2
        }
      }
    )
    expect(days[0].dinner?.recipeId).toBe('bacon')
    expect(days[1].noSuitableOption?.reasons).toEqual([
      {
        rule: 'proteinFamilyGap',
        proteinFamilyIds: [
          FAM_PORK
        ]
      }
    ])
  })

  // The contract (#62): a gap of N days lets a repeat come N days later.
  it('lets the protein come back when the gap has passed', () => {
    const days = generate(
      [
        recipe('bacon', 20, ING_BACON)
      ],
      {
        lastDay: '2026-12-18',
        settings: {
          proteinGapDays: 3
        }
      }
    )
    expect(days.map((d) => d.dinner?.recipeId ?? null)).toEqual([
      'bacon',
      null,
      null,
      'bacon',
      null
    ])
  })

  it('lets the family come back two days later with a gap of two', () => {
    const days = generate(
      [
        recipe('bacon', 20, ING_BACON),
        recipe('kotlett', 20, ING_KOTLETT)
      ],
      {
        lastDay: '2026-12-16',
        settings: {
          proteinFamilyGapDays: 2
        }
      }
    )
    // Pork on Monday and Wednesday is fine.
    expect(days.map((d) => d.dinner?.recipeId ?? null)).toEqual([
      'bacon',
      null,
      'bacon'
    ])
  })

  it('lets the recipe come back when the recipe gap has passed', () => {
    const days = generate(
      [
        recipe('soup', 20, null)
      ],
      {
        lastDay: '2026-12-16',
        settings: {
          recipeGapDays: 2
        }
      }
    )
    expect(days.map((d) => d.dinner?.recipeId ?? null)).toEqual([
      'soup',
      null,
      'soup'
    ])
  })

  it('spaces a favourite by the favourite gap, shorter, longer or 0 (#330)', () => {
    const planned = (favourite: boolean, gap: number) =>
      generate(
        [
          {
            ...recipe('soup', 20, null),
            favourite
          }
        ],
        {
          lastDay: '2026-12-16',
          settings: {
            recipeGapDays: 2,
            favouriteRecipeGapDays: gap
          }
        }
      ).map((d) => d.dinner?.recipeId ?? null)
    expect(planned(true, 0)).toEqual([
      'soup',
      'soup',
      'soup'
    ])
    expect(planned(true, 3)).toEqual([
      'soup',
      null,
      null
    ])
    // Any other recipe keeps the recipe gap.
    expect(planned(false, 0)).toEqual([
      'soup',
      null,
      'soup'
    ])
  })

  it('still spaces a favourite by its protein (#330)', () => {
    const days = generate(
      [
        {
          ...recipe('bacon', 20, ING_BACON),
          favourite: true
        }
      ],
      {
        lastDay: '2026-12-15',
        settings: {
          favouriteRecipeGapDays: 0,
          proteinGapDays: 7
        }
      }
    )
    expect(days[1].dinner).toBeNull()
  })

  it('rules nothing out with a gap of one day', () => {
    const days = generate(
      [
        recipe('bacon', 20, ING_BACON)
      ],
      {
        lastDay: '2026-12-15',
        settings: {
          recipeGapDays: 1,
          proteinGapDays: 1,
          proteinFamilyGapDays: 1
        }
      }
    )
    expect(days.map((d) => d.dinner?.recipeId ?? null)).toEqual([
      'bacon',
      'bacon'
    ])
  })

  it('lets recipes without a protein skip the protein gaps', () => {
    const days = generate(
      [
        recipe('soup', 20, null)
      ],
      {
        lastDay: '2026-12-16',
        settings: {
          proteinGapDays: 7,
          proteinFamilyGapDays: 7
        }
      }
    )
    expect(days.map((d) => d.dinner?.recipeId)).toEqual([
      'soup',
      'soup',
      'soup'
    ])
  })

  it('looks back into the previous plan', () => {
    const days = generate(
      [
        recipe('bacon', 20, ING_BACON),
        recipe('kyckling', 20, ING_KYCKLING)
      ],
      {
        settings: {
          recipeGapDays: 5,
          proteinFamilyGapDays: 3
        },
        earlier: [
          day('2026-12-12', 'kyckling'),
          day('2026-12-13', 'bacon')
        ]
      }
    )
    expect(days[0].noSuitableOption?.reasons).toEqual([
      {
        rule: 'proteinFamilyGap',
        proteinFamilyIds: [
          FAM_PORK,
          FAM_CHICKEN
        ]
      },
      {
        rule: 'recipeGap'
      }
    ])
  })

  it('lists every rule that ruled a recipe out, events first', () => {
    const days = generate(
      [
        recipe('slow', 60, null),
        recipe('bacon', 20, ING_BACON)
      ],
      {
        settings: {
          maxCookingMinutes: {
            ...settings.maxCookingMinutes,
            monday: 45
          },
          proteinGapDays: 7
        },
        earlier: [
          day('2026-12-13', 'bacon')
        ],
        events: [
          {
            id: 'e1',
            date: '2026-12-14',
            note: null,
            kind: 'limitedTime',
            maxMinutes: 30
          }
        ]
      }
    )
    // The day's time limit replaces Monday's 45 minutes, so only it counts.
    expect(
      days[0].noSuitableOption?.reasons.map((reason) => reason.rule)
    ).toEqual([
      'limitedTime',
      'proteinGap'
    ])
  })

  it('lets a time limit allow more time than the weekday’s (#67)', () => {
    const days = generate(
      [
        recipe('slow', 60, null)
      ],
      {
        settings: {
          maxCookingMinutes: {
            ...settings.maxCookingMinutes,
            monday: 45
          }
        },
        events: [
          {
            id: 'e1',
            date: '2026-12-14',
            note: null,
            kind: 'limitedTime',
            maxMinutes: 90
          }
        ]
      }
    )
    expect(days[0].dinner?.recipeId).toBe('slow')
    expect(days[0].brokenRules).toEqual([])
  })

  it('says when no recipe has a special day’s tag', () => {
    const days = generate(
      [
        recipe('soup', 20, null)
      ],
      {
        events: [
          {
            id: 'e1',
            date: '2026-12-14',
            note: null,
            kind: 'special',
            tag: 'Kräftor'
          }
        ]
      }
    )
    expect(days[0].noSuitableOption?.reasons).toEqual([
      {
        rule: 'special',
        tag: 'Kräftor'
      }
    ])
  })

  it('doesn’t flag a no-dinner day', () => {
    const days = generate([], {
      events: [
        {
          id: 'e1',
          date: '2026-12-14',
          note: null,
          kind: 'noDinner'
        }
      ]
    })
    expect(days[0]).toEqual({
      date: '2026-12-14',
      dinner: null,
      noSuitableOption: null,
      brokenRules: [],
      swapDates: []
    })
  })

  it('flags a day with no main recipes at all, with no rule', () => {
    expect(generate([])[0].noSuitableOption).toEqual({
      reasons: []
    })
  })
})

describe('slotRuleLabel', () => {
  const names = {
    ingredients,
    proteinFamilies: families
  }

  it('describes each rule', () => {
    const tuesday = '2026-12-15'
    const rules: SlotRule[] = [
      {
        rule: 'limitedTime',
        maxMinutes: 20
      },
      {
        rule: 'weekdayTime',
        maxMinutes: 30
      },
      {
        rule: 'special',
        tag: 'Fest'
      },
      {
        rule: 'proteinGap',
        ingredientIds: [
          ING_BACON,
          ING_KYCKLING
        ]
      },
      {
        rule: 'proteinFamilyGap',
        proteinFamilyIds: [
          FAM_PORK
        ]
      },
      {
        rule: 'recipeGap'
      }
    ]
    expect(rules.map((rule) => slotRuleLabel(rule, tuesday, names))).toEqual([
      tk('plan.slotRules.limitedTime', {
        minutes: 20
      }),
      tk('plan.slotRules.weekdayTime', {
        minutes: 30,
        weekdays: tk('plan.slotRules.weekdayPlural.tuesday')
      }),
      tk('plan.slotRules.special', {
        tag: 'Fest'
      }),
      tk('plan.slotRules.proteinGapNamed', {
        names: 'bacon och kycklingfilé'
      }),
      tk('plan.slotRules.proteinFamilyGapNamed', {
        names: 'fläsk'
      }),
      tk('plan.slotRules.recipeGap')
    ])
  })

  it('leaves out names it doesn’t know', () => {
    expect(
      slotRuleLabel(
        {
          rule: 'proteinGap',
          ingredientIds: [
            'gone'
          ]
        },
        '2026-12-15'
      )
    ).toBe(tk('plan.slotRules.proteinGap'))
  })

  it('explains a flag with no rule', () => {
    expect(
      noSuitableOptionLines(
        {
          reasons: []
        },
        '2026-12-15'
      )
    ).toEqual([
      tk('plan.slotRules.noCandidates')
    ])
  })

  it('says the recipe bank has no mains only when that is the cause (#206)', () => {
    const lines = (recipes: Recipe[]) =>
      noSuitableOptionLines(
        {
          reasons: []
        },
        '2026-12-15',
        {
          recipes
        }
      )
    const side = {
      ...recipe('ris', 20, null),
      isSide: true
    }
    expect(lines([])).toEqual([
      tk('plan.slotRules.noMainRecipes')
    ])
    expect(
      lines([
        side
      ])
    ).toEqual([
      tk('plan.slotRules.noMainRecipes')
    ])
    // Every main has a special tag, so an ordinary day has no candidates.
    expect(
      lines([
        side,
        recipe('wraps', 20, ING_BACON, [
          'Fest'
        ])
      ])
    ).toEqual([
      tk('plan.slotRules.noCandidates')
    ])
  })
})

describe('candidateRuleLabel (#65)', () => {
  it('names the special-tag rules a recipe breaks', () => {
    expect(
      candidateRuleLabel(
        {
          rule: 'missingTag',
          tag: 'Kräftor'
        },
        '2026-12-15'
      )
    ).toBe(
      tk('plan.slotRules.missingTag', {
        tag: 'Kräftor'
      })
    )
    expect(
      candidateRuleLabel(
        {
          rule: 'specialRecipe',
          tags: [
            'Fest',
            'Jul'
          ]
        },
        '2026-12-15'
      )
    ).toBe(
      tk('plan.slotRules.specialRecipe', {
        tags: 'Fest och Jul'
      })
    )
  })

  it('labels the other rules like the flag', () => {
    expect(
      candidateRuleLabel(
        {
          rule: 'weekdayTime',
          maxMinutes: 30
        },
        '2026-12-15'
      )
    ).toBe(
      tk('plan.slotRules.weekdayTime', {
        minutes: 30,
        weekdays: tk('plan.slotRules.weekdayPlural.tuesday')
      })
    )
  })

  it('names the side that takes too long, its time and the limit (#341)', () => {
    const side = {
      recipeId: REC_ROSTAD_BROCCOLI,
      cookingMinutes: 30
    }
    for (const rule of [
      'limitedTime',
      'weekdayTime'
    ] as const) {
      expect(
        candidateRuleLabel(
          {
            rule,
            maxMinutes: 20,
            side
          },
          '2026-12-15',
          {
            recipes: seedRecipes()
          }
        )
      ).toBe(
        tk('plan.slotRules.sideTime', {
          side: 'Ugnsrostad broccoli',
          minutes: 30,
          max: 20
        })
      )
    }
  })
})
