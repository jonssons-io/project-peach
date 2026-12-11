// Extra demo data for the dev mock (VITE_MOCK_API=true), added in #77 so a
// plan fills up and the shopping lists, recipes, ingredients and freezer
// have enough in them to try things out. It's loaded only by
// src/api/mocks.ts, on top of each feature's own small seed, which the tests
// use. TODO: delete with the mocks once the backend serves everything.

import type { FreezerPack } from '@/features/freezer/api'
import { daysAgoIso } from '@/features/freezer/labels'
import type { FreezerMeal } from '@/features/freezer/meals-api'
import type {
  BaseUnit,
  Ingredient,
  ProteinFamily,
  StoreCategory
} from '@/features/ingredients/api'
import type { Recipe, RecipeLine } from '@/features/recipes/api'

export const demoStoreCategories: StoreCategory[] = [
  {
    id: 'cat-brod',
    name: 'Bröd'
  },
  {
    id: 'cat-frys',
    name: 'Frys'
  }
]

export const demoProteinFamilies: ProteinFamily[] = [
  {
    id: 'fam-fisk',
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
    'ing-kyckling',
    'Kycklingfilé',
    'cat-chark',
    'g',
    true,
    protein('fam-kyckling')
  ],
  [
    'ing-falukorv',
    'Falukorv',
    'cat-chark',
    'g',
    true,
    protein('fam-flask', {})
  ],
  [
    'ing-lax',
    'Laxfilé',
    'cat-chark',
    'g',
    true,
    protein('fam-fisk')
  ],
  [
    'ing-lok',
    'Gul lök',
    'cat-frukt',
    'g',
    false
  ],
  [
    'ing-vitlok',
    'Vitlök',
    'cat-frukt',
    'g',
    false
  ],
  [
    'ing-potatis',
    'Potatis',
    'cat-frukt',
    'g',
    false
  ],
  [
    'ing-morot',
    'Morötter',
    'cat-frukt',
    'g',
    true
  ],
  [
    'ing-paprika',
    'Paprika',
    'cat-frukt',
    'g',
    true
  ],
  [
    'ing-tomat',
    'Tomater',
    'cat-frukt',
    'g',
    true
  ],
  [
    'ing-gurka',
    'Gurka',
    'cat-frukt',
    'g',
    true
  ],
  [
    'ing-sallad',
    'Isbergssallad',
    'cat-frukt',
    'g',
    true
  ],
  [
    'ing-citron',
    'Citron',
    'cat-frukt',
    'pieces',
    true
  ],
  [
    'ing-purjo',
    'Purjolök',
    'cat-frukt',
    'g',
    true
  ],
  [
    'ing-avokado',
    'Avokado',
    'cat-frukt',
    'pieces',
    true
  ],
  [
    'ing-mjolk',
    'Mjölk',
    'cat-mejeri',
    'ml',
    true
  ],
  [
    'ing-smor',
    'Smör',
    'cat-mejeri',
    'g',
    false
  ],
  [
    'ing-ost',
    'Riven ost',
    'cat-mejeri',
    'g',
    false
  ],
  [
    'ing-creme',
    'Crème fraiche',
    'cat-mejeri',
    'ml',
    true
  ],
  [
    'ing-agg',
    'Ägg',
    'cat-mejeri',
    'pieces',
    false
  ],
  [
    'ing-pasta',
    'Pasta',
    'cat-skafferi',
    'g',
    false
  ],
  [
    'ing-ris',
    'Ris',
    'cat-skafferi',
    'g',
    false
  ],
  [
    'ing-krossade',
    'Krossade tomater',
    'cat-skafferi',
    'g',
    false
  ],
  [
    'ing-kokos',
    'Kokosmjölk',
    'cat-skafferi',
    'ml',
    false
  ],
  [
    'ing-buljong',
    'Buljongtärning',
    'cat-skafferi',
    'pieces',
    false
  ],
  [
    'ing-tacokrydda',
    'Tacokrydda',
    'cat-skafferi',
    'g',
    false
  ],
  [
    'ing-soja',
    'Soja',
    'cat-skafferi',
    'ml',
    false
  ],
  [
    'ing-artor',
    'Gröna ärtor',
    'cat-frys',
    'g',
    false,
    {
      canBeFrozen: true,
      freezerMode: 'loose',
      thawDaysAhead: null
    }
  ],
  [
    'ing-hamburgerbrod',
    'Hamburgerbröd',
    'cat-brod',
    'pieces',
    true,
    {
      canBeFrozen: true,
      freezerMode: 'loose',
      thawDaysAhead: 0
    }
  ]
]

export const demoIngredients: Ingredient[] = INGREDIENTS.map(
  ([id, name, storeCategoryId, baseUnit, fresh, extra]) => ({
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
  emoji?: string | null
}

const RECIPES: RecipeSeed[] = [
  {
    id: 'rec-kokoskyckling',
    name: 'Kycklinggryta med kokos',
    minutes: 35,
    lines: [
      [
        'ing-kyckling',
        600
      ],
      [
        'ing-kokos',
        400
      ],
      [
        'ing-paprika',
        200
      ],
      [
        'ing-lok',
        150
      ],
      [
        'ing-ris',
        300
      ]
    ],
    protein: 'ing-kyckling',
    freezable: true
  },
  {
    id: 'rec-ugnslax',
    name: 'Ugnsbakad lax med potatis',
    minutes: 40,
    lines: [
      [
        'ing-lax',
        500
      ],
      [
        'ing-potatis',
        800
      ],
      [
        'ing-citron',
        1
      ],
      [
        'ing-creme',
        200
      ]
    ],
    protein: 'ing-lax'
  },
  {
    id: 'rec-carbonara',
    name: 'Pasta carbonara',
    minutes: 20,
    lines: [
      [
        'ing-pasta',
        400
      ],
      [
        'ing-bacon',
        140
      ],
      [
        'ing-agg',
        4
      ],
      [
        'ing-ost',
        100
      ]
    ],
    protein: 'ing-bacon'
  },
  {
    id: 'rec-tacos',
    name: 'Tacos',
    minutes: 30,
    lines: [
      [
        'ing-notfars',
        500
      ],
      [
        'ing-tacokrydda',
        28
      ],
      [
        'ing-tortilla',
        8
      ],
      [
        'ing-tomat',
        200
      ],
      [
        'ing-gurka',
        150
      ],
      [
        'ing-sallad',
        100
      ],
      [
        'ing-ost',
        100
      ],
      [
        'ing-avokado',
        2
      ]
    ],
    protein: 'ing-notfars',
    emoji: '🌮'
  },
  {
    id: 'rec-falukorv',
    name: 'Falukorv med potatismos',
    minutes: 30,
    lines: [
      [
        'ing-falukorv',
        600
      ],
      [
        'ing-potatis',
        800
      ],
      [
        'ing-mjolk',
        200
      ],
      [
        'ing-smor',
        30
      ]
    ],
    protein: 'ing-falukorv'
  },
  {
    id: 'rec-hamburgare',
    name: 'Hamburgare',
    minutes: 30,
    lines: [
      [
        'ing-notfars',
        500
      ],
      [
        'ing-hamburgerbrod',
        4
      ],
      [
        'ing-sallad',
        100
      ],
      [
        'ing-tomat',
        150
      ],
      [
        'ing-lok',
        100
      ]
    ],
    protein: 'ing-notfars',
    emoji: '🍔'
  },
  {
    id: 'rec-wok',
    name: 'Kycklingwok',
    minutes: 25,
    lines: [
      [
        'ing-kyckling',
        500
      ],
      [
        'ing-ris',
        300
      ],
      [
        'ing-paprika',
        200
      ],
      [
        'ing-morot',
        200
      ],
      [
        'ing-soja',
        50
      ],
      [
        'ing-vitlok',
        10
      ]
    ],
    protein: 'ing-kyckling'
  },
  {
    id: 'rec-laxpasta',
    name: 'Laxpasta med citron',
    minutes: 25,
    lines: [
      [
        'ing-lax',
        300
      ],
      [
        'ing-pasta',
        400
      ],
      [
        'ing-creme',
        200
      ],
      [
        'ing-citron',
        1
      ]
    ],
    protein: 'ing-lax'
  },
  {
    id: 'rec-soppa',
    name: 'Grönsakssoppa',
    minutes: 40,
    lines: [
      [
        'ing-morot',
        300
      ],
      [
        'ing-potatis',
        400
      ],
      [
        'ing-purjo',
        200
      ],
      [
        'ing-buljong',
        2
      ],
      [
        'ing-creme',
        100
      ]
    ],
    leftoverFriendly: true,
    freezable: true,
    emoji: '🥕'
  },
  {
    id: 'rec-chili',
    name: 'Chili con carne',
    servings: 6,
    minutes: 50,
    lines: [
      [
        'ing-notfars',
        500
      ],
      [
        'ing-krossade',
        800
      ],
      [
        'ing-paprika',
        200
      ],
      [
        'ing-lok',
        150
      ],
      [
        'ing-vitlok',
        10
      ],
      [
        'ing-ris',
        400
      ]
    ],
    protein: 'ing-notfars',
    leftoverFriendly: true,
    freezable: true,
    emoji: '🌶️'
  },
  {
    id: 'rec-ugnskyckling',
    name: 'Ugnskyckling med rotfrukter',
    minutes: 55,
    lines: [
      [
        'ing-kyckling',
        600
      ],
      [
        'ing-potatis',
        600
      ],
      [
        'ing-morot',
        300
      ],
      [
        'ing-lok',
        150
      ]
    ],
    protein: 'ing-kyckling'
  },
  {
    id: 'rec-pyttipanna',
    name: 'Pyttipanna',
    minutes: 30,
    lines: [
      [
        'ing-potatis',
        800
      ],
      [
        'ing-falukorv',
        300
      ],
      [
        'ing-lok',
        150
      ],
      [
        'ing-agg',
        4
      ]
    ],
    protein: 'ing-falukorv'
  },
  {
    id: 'rec-tomatpasta',
    name: 'Spaghetti med tomatsås',
    minutes: 25,
    lines: [
      [
        'ing-pasta',
        400
      ],
      [
        'ing-krossade',
        400
      ],
      [
        'ing-vitlok',
        10
      ],
      [
        'ing-ost',
        100
      ]
    ],
    emoji: '🍝'
  },
  {
    id: 'rec-fiskgratang',
    name: 'Fiskgratäng med ärtor',
    minutes: 45,
    lines: [
      [
        'ing-lax',
        400
      ],
      [
        'ing-potatis',
        600
      ],
      [
        'ing-creme',
        300
      ],
      [
        'ing-artor',
        200
      ]
    ],
    protein: 'ing-lax'
  },
  {
    id: 'rec-gronsallad',
    name: 'Grönsallad',
    minutes: 10,
    lines: [
      [
        'ing-sallad',
        150
      ],
      [
        'ing-gurka',
        150
      ],
      [
        'ing-tomat',
        150
      ]
    ],
    isSide: true
  }
]

export const demoRecipes: Recipe[] = RECIPES.map((seed) => ({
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
  sides: [],
  specialTags: [],
  mainProteinIngredientId: seed.protein ?? null,
  emoji: seed.emoji ?? null
}))

export function demoPacks(today = new Date()): FreezerPack[] {
  const packs: [
    string,
    number,
    number
  ][] = [
    [
      'ing-kyckling',
      600,
      14
    ],
    [
      'ing-kyckling',
      500,
      30
    ],
    [
      'ing-lax',
      400,
      6
    ],
    [
      'ing-notfars',
      500,
      25
    ],
    [
      'ing-notfars',
      500,
      4
    ],
    [
      'ing-artor',
      450,
      40
    ],
    [
      'ing-hamburgerbrod',
      8,
      10
    ]
  ]
  return packs.map(([ingredientId, size, daysAgo], i) => ({
    id: `pack-demo-${i + 1}`,
    ingredientId,
    size,
    addedOn: daysAgoIso(daysAgo, today)
  }))
}

export function demoMeals(today = new Date()): FreezerMeal[] {
  return [
    {
      id: 'meal-demo-chili',
      recipeId: 'rec-chili',
      servings: 4,
      addedOn: daysAgoIso(16, today),
      plannedFor: null
    },
    {
      id: 'meal-demo-soppa',
      recipeId: 'rec-soppa',
      servings: 2,
      addedOn: daysAgoIso(8, today),
      plannedFor: null
    }
  ]
}
