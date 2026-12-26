// Extra demo data for the dev mock (VITE_MOCK_API=true), added in #77 so a
// plan fills up and the shopping lists, recipes, ingredients and freezer
// have enough in them to try things out. It's loaded only by
// src/api/mocks.ts, on top of each feature's own small seed, which the tests
// use. TODO: delete with the mocks once the backend serves everything.

import {
  MEAL_DEMO_CHILI,
  MEAL_DEMO_SOPPA,
  REC_CARBONARA,
  REC_CHILI,
  REC_COLESLAW,
  REC_FALUKORV,
  REC_FISKGRATANG,
  REC_GRONSALLAD,
  REC_HAMBURGARE,
  REC_JERK_PORK,
  REC_KOKOSKYCKLING,
  REC_LAXPASTA,
  REC_MOS,
  REC_PYTTIPANNA,
  REC_SMORGASAR,
  REC_SOPPA,
  REC_TACOS,
  REC_TOMATPASTA,
  REC_UGNSKYCKLING,
  REC_UGNSLAX,
  REC_WOK
} from '@/api/mock-ids'
import type { FreezerPack } from '@/features/freezer/api'
import { daysAgoIso } from '@/features/freezer/labels'
import type { FreezerMeal } from '@/features/freezer/meals-api'
import type {
  BaseUnit,
  Ingredient,
  ProteinFamily,
  StoreCategory
} from '@/features/ingredients/api'
import type { PreferredSide, Recipe, RecipeLine } from '@/features/recipes/api'
import {
  CAT_BROD,
  CAT_CHARK,
  CAT_FRUKT,
  CAT_FRYS,
  CAT_MEJERI,
  CAT_SKAFFERI,
  FAM_FISK,
  FAM_FLASK,
  FAM_KYCKLING,
  ING_AGG,
  ING_ARTOR,
  ING_AVOKADO,
  ING_BACON,
  ING_BULJONG,
  ING_CITRON,
  ING_CREME,
  ING_FALUKORV,
  ING_FLASKFILE,
  ING_GURKA,
  ING_HAMBURGERBROD,
  ING_KOKOS,
  ING_KROSSADE,
  ING_KYCKLING,
  ING_LAX,
  ING_LOK,
  ING_MJOLK,
  ING_MOROT,
  ING_NOTFARS,
  ING_OST,
  ING_PAPRIKA,
  ING_PASTA,
  ING_POTATIS,
  ING_PURJO,
  ING_RIS,
  ING_SALLAD,
  ING_SMOR,
  ING_SOJA,
  ING_TACOKRYDDA,
  ING_TOMAT,
  ING_TORTILLA,
  ING_VITKAL,
  ING_VITLOK,
  PACK_DEMO_ARTOR,
  PACK_DEMO_HAMBURGERBROD,
  PACK_DEMO_KYCKLING_1,
  PACK_DEMO_KYCKLING_2,
  PACK_DEMO_LAX,
  PACK_DEMO_NOTFARS_1,
  PACK_DEMO_NOTFARS_2
} from './mock-ids'

export const demoStoreCategories: StoreCategory[] = [
  {
    id: CAT_BROD,
    name: 'Bröd'
  },
  {
    id: CAT_FRYS,
    name: 'Frys'
  }
]

export const demoProteinFamilies: ProteinFamily[] = [
  {
    id: FAM_FISK,
    name: 'Fisk',
    emoji: '🐟'
  }
]

type IngredientSeed = [
  id: string,
  name: string,
  category: string,
  unit: BaseUnit,
  fresh: boolean,
  extra?: Partial<Ingredient>
]

const protein = (
  family: string,
  freezer: Partial<Ingredient> = {
    canBeFrozen: true,
    freezerMode: 'wholePack',
    thawDaysAhead: 1
  }
): Partial<Ingredient> => ({
  isProtein: true,
  proteinFamilyId: family,
  ...freezer
})

const INGREDIENTS: IngredientSeed[] = [
  [
    ING_KYCKLING,
    'Kycklingfilé',
    CAT_CHARK,
    'g',
    false,
    protein(FAM_KYCKLING)
  ],
  [
    ING_FALUKORV,
    'Falukorv',
    CAT_CHARK,
    'g',
    true,
    protein(FAM_FLASK, {})
  ],
  [
    ING_LAX,
    'Laxfilé',
    CAT_CHARK,
    'g',
    false,
    protein(FAM_FISK)
  ],
  [
    ING_LOK,
    'Gul lök',
    CAT_FRUKT,
    'g',
    false
  ],
  [
    ING_VITLOK,
    'Vitlök',
    CAT_FRUKT,
    'g',
    false
  ],
  [
    ING_POTATIS,
    'Potatis',
    CAT_FRUKT,
    'g',
    false
  ],
  [
    ING_MOROT,
    'Morötter',
    CAT_FRUKT,
    'g',
    true
  ],
  [
    ING_PAPRIKA,
    'Paprika',
    CAT_FRUKT,
    'g',
    true
  ],
  [
    ING_VITKAL,
    'Vitkål',
    CAT_FRUKT,
    'g',
    false
  ],
  [
    ING_TOMAT,
    'Tomater',
    CAT_FRUKT,
    'g',
    true
  ],
  [
    ING_GURKA,
    'Gurka',
    CAT_FRUKT,
    'g',
    true
  ],
  [
    ING_SALLAD,
    'Isbergssallad',
    CAT_FRUKT,
    'g',
    true
  ],
  [
    ING_CITRON,
    'Citron',
    CAT_FRUKT,
    'pieces',
    true
  ],
  [
    ING_PURJO,
    'Purjolök',
    CAT_FRUKT,
    'g',
    true
  ],
  [
    ING_AVOKADO,
    'Avokado',
    CAT_FRUKT,
    'pieces',
    true
  ],
  [
    ING_MJOLK,
    'Mjölk',
    CAT_MEJERI,
    'ml',
    true
  ],
  [
    ING_SMOR,
    'Smör',
    CAT_MEJERI,
    'g',
    false
  ],
  [
    ING_OST,
    'Riven ost',
    CAT_MEJERI,
    'g',
    false
  ],
  [
    ING_CREME,
    'Crème fraiche',
    CAT_MEJERI,
    'ml',
    true
  ],
  [
    ING_AGG,
    'Ägg',
    CAT_MEJERI,
    'pieces',
    false
  ],
  [
    ING_PASTA,
    'Pasta',
    CAT_SKAFFERI,
    'g',
    false
  ],
  [
    ING_RIS,
    'Ris',
    CAT_SKAFFERI,
    'g',
    false
  ],
  [
    ING_KROSSADE,
    'Krossade tomater',
    CAT_SKAFFERI,
    'g',
    false
  ],
  [
    ING_KOKOS,
    'Kokosmjölk',
    CAT_SKAFFERI,
    'ml',
    false
  ],
  [
    ING_BULJONG,
    'Buljongtärning',
    CAT_SKAFFERI,
    'pieces',
    false
  ],
  [
    ING_TACOKRYDDA,
    'Tacokrydda',
    CAT_SKAFFERI,
    'g',
    false
  ],
  [
    ING_SOJA,
    'Soja',
    CAT_SKAFFERI,
    'ml',
    false
  ],
  [
    ING_ARTOR,
    'Gröna ärtor',
    CAT_FRYS,
    'g',
    false,
    {
      canBeFrozen: true,
      freezerMode: 'loose',
      thawDaysAhead: null
    }
  ],
  [
    ING_HAMBURGERBROD,
    'Hamburgerbröd',
    CAT_BROD,
    'pieces',
    false,
    {
      canBeFrozen: true,
      freezerMode: 'loose',
      thawDaysAhead: 0
    }
  ]
]

export const demoIngredients: Ingredient[] = INGREDIENTS.map(
  ([id, name, storeCategoryId, baseUnit, fresh, extra]) => ({
    unused: null,
    id,
    name,
    storeCategoryId,
    baseUnit,
    fresh,
    canBeFrozen: false,
    freezerMode: null,
    thawDaysAhead: null,
    isProtein: false,
    proteinFamilyId: null,
    ...extra
  })
)

type RecipeSeed = {
  id: string
  name: string
  servings?: number
  minutes: number
  lines: [
    string,
    number
  ][]
  protein?: string | null
  leftoverFriendly?: boolean
  freezable?: boolean
  isSide?: boolean
  favourite?: boolean
  emoji?: string | null
}

const RECIPES: RecipeSeed[] = [
  {
    id: REC_KOKOSKYCKLING,
    name: 'Kycklinggryta med kokos',
    minutes: 35,
    lines: [
      [
        ING_KYCKLING,
        600
      ],
      [
        ING_KOKOS,
        400
      ],
      [
        ING_PAPRIKA,
        200
      ],
      [
        ING_LOK,
        150
      ],
      [
        ING_RIS,
        300
      ]
    ],
    protein: ING_KYCKLING,
    freezable: true
  },
  {
    id: REC_UGNSLAX,
    name: 'Ugnsbakad lax med potatis',
    minutes: 40,
    lines: [
      [
        ING_LAX,
        500
      ],
      [
        ING_POTATIS,
        800
      ],
      [
        ING_CITRON,
        1
      ],
      [
        ING_CREME,
        200
      ]
    ],
    protein: ING_LAX
  },
  {
    id: REC_CARBONARA,
    name: 'Pasta carbonara',
    favourite: true,
    minutes: 20,
    lines: [
      [
        ING_PASTA,
        400
      ],
      [
        ING_BACON,
        140
      ],
      [
        ING_AGG,
        4
      ],
      [
        ING_OST,
        100
      ]
    ],
    protein: ING_BACON
  },
  {
    id: REC_TACOS,
    name: 'Tacos',
    favourite: true,
    minutes: 30,
    lines: [
      [
        ING_NOTFARS,
        500
      ],
      [
        ING_TACOKRYDDA,
        28
      ],
      [
        ING_TORTILLA,
        8
      ],
      [
        ING_TOMAT,
        200
      ],
      [
        ING_GURKA,
        150
      ],
      [
        ING_SALLAD,
        100
      ],
      [
        ING_OST,
        100
      ],
      [
        ING_AVOKADO,
        2
      ]
    ],
    protein: ING_NOTFARS,
    emoji: '🌮'
  },
  {
    id: REC_FALUKORV,
    name: 'Falukorv med potatismos',
    minutes: 30,
    lines: [
      [
        ING_FALUKORV,
        600
      ],
      [
        ING_POTATIS,
        800
      ],
      [
        ING_MJOLK,
        200
      ],
      [
        ING_SMOR,
        30
      ]
    ],
    protein: ING_FALUKORV
  },
  {
    id: REC_HAMBURGARE,
    name: 'Hamburgare',
    minutes: 30,
    lines: [
      [
        ING_NOTFARS,
        500
      ],
      [
        ING_HAMBURGERBROD,
        4
      ],
      [
        ING_SALLAD,
        100
      ],
      [
        ING_TOMAT,
        150
      ],
      [
        ING_LOK,
        100
      ]
    ],
    protein: ING_NOTFARS,
    emoji: '🍔'
  },
  {
    id: REC_WOK,
    name: 'Kycklingwok',
    minutes: 25,
    lines: [
      [
        ING_KYCKLING,
        500
      ],
      [
        ING_RIS,
        300
      ],
      [
        ING_PAPRIKA,
        200
      ],
      [
        ING_MOROT,
        200
      ],
      [
        ING_SOJA,
        50
      ],
      [
        ING_VITLOK,
        10
      ]
    ],
    protein: ING_KYCKLING
  },
  {
    id: REC_LAXPASTA,
    name: 'Laxpasta med citron',
    minutes: 25,
    lines: [
      [
        ING_LAX,
        300
      ],
      [
        ING_PASTA,
        400
      ],
      [
        ING_CREME,
        200
      ],
      [
        ING_CITRON,
        1
      ]
    ],
    protein: ING_LAX
  },
  {
    id: REC_SOPPA,
    name: 'Grönsakssoppa',
    minutes: 40,
    lines: [
      [
        ING_MOROT,
        300
      ],
      [
        ING_POTATIS,
        400
      ],
      [
        ING_PURJO,
        200
      ],
      [
        ING_BULJONG,
        2
      ],
      [
        ING_CREME,
        100
      ]
    ],
    leftoverFriendly: true,
    freezable: true,
    emoji: '🥕'
  },
  {
    id: REC_CHILI,
    name: 'Chili con carne',
    servings: 6,
    minutes: 50,
    lines: [
      [
        ING_NOTFARS,
        500
      ],
      [
        ING_KROSSADE,
        800
      ],
      [
        ING_PAPRIKA,
        200
      ],
      [
        ING_LOK,
        150
      ],
      [
        ING_VITLOK,
        10
      ],
      [
        ING_RIS,
        400
      ]
    ],
    protein: ING_NOTFARS,
    leftoverFriendly: true,
    freezable: true,
    emoji: '🌶️'
  },
  {
    id: REC_UGNSKYCKLING,
    name: 'Ugnskyckling med rotfrukter',
    minutes: 55,
    lines: [
      [
        ING_KYCKLING,
        600
      ],
      [
        ING_POTATIS,
        600
      ],
      [
        ING_MOROT,
        300
      ],
      [
        ING_LOK,
        150
      ]
    ],
    protein: ING_KYCKLING
  },
  {
    id: REC_PYTTIPANNA,
    name: 'Pyttipanna',
    minutes: 30,
    lines: [
      [
        ING_POTATIS,
        800
      ],
      [
        ING_FALUKORV,
        300
      ],
      [
        ING_LOK,
        150
      ],
      [
        ING_AGG,
        4
      ]
    ],
    protein: ING_FALUKORV
  },
  {
    id: REC_TOMATPASTA,
    name: 'Spaghetti med tomatsås',
    minutes: 25,
    lines: [
      [
        ING_PASTA,
        400
      ],
      [
        ING_KROSSADE,
        400
      ],
      [
        ING_VITLOK,
        10
      ],
      [
        ING_OST,
        100
      ]
    ],
    emoji: '🍝'
  },
  {
    id: REC_FISKGRATANG,
    name: 'Fiskgratäng med ärtor',
    minutes: 45,
    lines: [
      [
        ING_LAX,
        400
      ],
      [
        ING_POTATIS,
        600
      ],
      [
        ING_CREME,
        300
      ],
      [
        ING_ARTOR,
        200
      ]
    ],
    protein: ING_LAX
  },
  // A main that needs no cooking, for a "Bara värma" day (#342).
  {
    id: REC_SMORGASAR,
    name: 'Avokadosmörgåsar',
    minutes: 0,
    lines: [
      [
        ING_HAMBURGERBROD,
        4
      ],
      [
        ING_AVOKADO,
        2
      ],
      [
        ING_TOMAT,
        150
      ]
    ],
    protein: null,
    emoji: '🥪'
  },
  {
    id: REC_GRONSALLAD,
    name: 'Grönsallad',
    // Nothing is cooked, so a "Bara värma" day can have it (#342).
    minutes: 0,
    lines: [
      [
        ING_SALLAD,
        150
      ],
      [
        ING_GURKA,
        150
      ],
      [
        ING_TOMAT,
        150
      ]
    ],
    isSide: true
  },
  // The example of leftovers per side (#339): coleslaw is cooked bigger with
  // the pork, and mash is made again on the leftovers day. The mash takes longer
  // than the pork, so a day with it takes 45 minutes (#362).
  {
    id: REC_JERK_PORK,
    name: 'Jerk Pork',
    minutes: 40,
    servings: 3,
    lines: [
      [
        ING_FLASKFILE,
        500
      ],
      [
        ING_LOK,
        100
      ]
    ],
    protein: ING_FLASKFILE,
    leftoverFriendly: true
  },
  {
    id: REC_COLESLAW,
    name: 'Coleslaw',
    minutes: 15,
    servings: 5,
    lines: [
      [
        ING_VITKAL,
        500
      ],
      [
        ING_MOROT,
        200
      ],
      [
        ING_CREME,
        200
      ]
    ],
    isSide: true,
    leftoverFriendly: true
  },
  {
    id: REC_MOS,
    name: 'Mos',
    minutes: 45,
    lines: [
      [
        ING_POTATIS,
        1000
      ],
      [
        ING_MJOLK,
        200
      ],
      [
        ING_SMOR,
        50
      ]
    ],
    isSide: true
  }
]

const ingredientSide = (
  ingredientId: string,
  amount: number,
  always: boolean
): PreferredSide => ({
  kind: 'ingredient',
  ingredientId,
  always,
  amount
})
const sallad = (
  always: boolean,
  servings: number | null = null
): PreferredSide => ({
  kind: 'recipe',
  recipeId: REC_GRONSALLAD,
  always,
  servings
})

/**
 * The mains' preferred sides, so the plan shows sides (#73): served every
 * time, or one of the varied ones (#338).
 */
const SIDES: Record<string, PreferredSide[]> = {
  [REC_KOKOSKYCKLING]: [
    ingredientSide(ING_RIS, 300, true)
  ],
  [REC_UGNSLAX]: [
    sallad(true),
    ingredientSide(ING_ARTOR, 200, true),
    ingredientSide(ING_POTATIS, 800, false),
    ingredientSide(ING_RIS, 300, false)
  ],
  [REC_TACOS]: [
    sallad(true, 6)
  ],
  [REC_FALUKORV]: [
    ingredientSide(ING_POTATIS, 800, true),
    ingredientSide(ING_ARTOR, 200, true)
  ],
  [REC_HAMBURGARE]: [
    sallad(true)
  ],
  [REC_WOK]: [
    ingredientSide(ING_RIS, 300, true)
  ],
  [REC_CHILI]: [
    ingredientSide(ING_RIS, 300, true),
    sallad(false)
  ],
  [REC_UGNSKYCKLING]: [
    sallad(true)
  ],
  [REC_PYTTIPANNA]: [
    sallad(true)
  ],
  [REC_JERK_PORK]: [
    {
      kind: 'recipe',
      recipeId: REC_COLESLAW,
      always: true,
      servings: 5
    },
    {
      kind: 'recipe',
      recipeId: REC_MOS,
      always: true,
      servings: 3
    }
  ],
  [REC_FISKGRATANG]: [
    sallad(false),
    ingredientSide(ING_ARTOR, 200, false)
  ]
}

export const demoRecipes: Recipe[] = RECIPES.map((seed) => ({
  unused: false,
  id: seed.id,
  name: seed.name,
  servings: seed.servings ?? 4,
  cookingMinutes: seed.minutes,
  lines: seed.lines.map(
    ([ingredientId, amount]): RecipeLine => ({
      ingredientId,
      amount
    })
  ),
  instructions: null,
  sourceUrl: null,
  leftoverFriendly: seed.leftoverFriendly ?? false,
  freezable: seed.freezable ?? false,
  isSide: seed.isSide ?? false,
  favourite: seed.favourite ?? false,
  sides: SIDES[seed.id] ?? [],
  specialTags: [],
  mainProteinIngredientId: seed.protein ?? null,
  emoji: seed.emoji ?? null
}))

export function demoPacks(today = new Date()): FreezerPack[] {
  const packs: [
    string,
    string,
    number,
    number
  ][] = [
    [
      PACK_DEMO_KYCKLING_1,
      ING_KYCKLING,
      600,
      14
    ],
    [
      PACK_DEMO_KYCKLING_2,
      ING_KYCKLING,
      500,
      30
    ],
    [
      PACK_DEMO_LAX,
      ING_LAX,
      400,
      6
    ],
    [
      PACK_DEMO_NOTFARS_1,
      ING_NOTFARS,
      500,
      25
    ],
    [
      PACK_DEMO_NOTFARS_2,
      ING_NOTFARS,
      500,
      4
    ],
    [
      PACK_DEMO_ARTOR,
      ING_ARTOR,
      450,
      40
    ],
    [
      PACK_DEMO_HAMBURGERBROD,
      ING_HAMBURGERBROD,
      8,
      10
    ]
  ]
  return packs.map(([id, ingredientId, size, daysAgo]) => ({
    id,
    ingredientId,
    size,
    addedOn: daysAgoIso(daysAgo, today),
    heldAmount: 0
  }))
}

export function demoMeals(today = new Date()): FreezerMeal[] {
  return [
    {
      id: MEAL_DEMO_CHILI,
      recipeId: REC_CHILI,
      servings: 4,
      addedOn: daysAgoIso(16, today),
      plannedFor: null,
      plannedFrom: null
    },
    {
      id: MEAL_DEMO_SOPPA,
      recipeId: REC_SOPPA,
      servings: 2,
      addedOn: daysAgoIso(8, today),
      plannedFor: null,
      plannedFrom: null
    }
  ]
}
