// PROVISIONAL (#45, #47): an in-memory stand-in for the ingredient, store
// category and protein family endpoints until the backend (#44, #46) serves
// them. It is loaded only
// when VITE_MOCK_API=true (see src/api/mocks.ts). Data lives for the page's
// lifetime and resets on reload.
import type {
  Ingredient,
  IngredientInput,
  ProteinFamily,
  ProteinFamilyInput,
  StoreCategory,
  StoreCategoryInput
} from './api'

type MockData = {
  storeCategories: StoreCategory[]
  proteinFamilies: ProteinFamily[]
  ingredients: Ingredient[]
}

export function seedData(): MockData {
  const storeCategories: StoreCategory[] = [
    {
      id: 'cat-chark',
      name: 'Chark'
    },
    {
      id: 'cat-frukt',
      name: 'Frukt och grönt'
    },
    {
      id: 'cat-mejeri',
      name: 'Mejeri'
    },
    {
      id: 'cat-skafferi',
      name: 'Skafferi'
    }
  ]
  const proteinFamilies: ProteinFamily[] = [
    {
      id: 'fam-flask',
      name: 'Fläsk',
      emoji: '🐷'
    },
    {
      id: 'fam-kyckling',
      name: 'Kyckling',
      emoji: '🐔'
    },
    {
      id: 'fam-not',
      name: 'Nöt',
      emoji: '🐮'
    }
  ]
  const ingredients: Ingredient[] = [
    {
      id: 'ing-bacon',
      name: 'Bacon',
      storeCategoryId: 'cat-chark',
      baseUnit: 'g',
      fresh: true,
      canBeFrozen: true,
      freezerMode: 'wholePack',
      thawDaysAhead: 1,
      isProtein: true,
      proteinFamilyId: 'fam-flask'
    },
    {
      id: 'ing-flaskfile',
      name: 'Fläskfilé',
      storeCategoryId: 'cat-chark',
      baseUnit: 'g',
      fresh: true,
      canBeFrozen: true,
      freezerMode: 'wholePack',
      thawDaysAhead: 1,
      isProtein: true,
      proteinFamilyId: 'fam-flask'
    },
    {
      id: 'ing-notfars',
      name: 'Nötfärs',
      storeCategoryId: 'cat-chark',
      baseUnit: 'g',
      fresh: true,
      canBeFrozen: true,
      freezerMode: 'wholePack',
      thawDaysAhead: 1,
      isProtein: true,
      proteinFamilyId: 'fam-not'
    },
    {
      id: 'ing-broccoli',
      name: 'Broccoli',
      storeCategoryId: 'cat-frukt',
      baseUnit: 'g',
      fresh: true,
      canBeFrozen: false,
      freezerMode: null,
      thawDaysAhead: null,
      isProtein: false,
      proteinFamilyId: null
    },
    {
      id: 'ing-gradde',
      name: 'Grädde',
      storeCategoryId: 'cat-mejeri',
      baseUnit: 'ml',
      fresh: true,
      canBeFrozen: false,
      freezerMode: null,
      thawDaysAhead: null,
      isProtein: false,
      proteinFamilyId: null
    },
    {
      id: 'ing-tortilla',
      name: 'Tortillabröd',
      storeCategoryId: 'cat-skafferi',
      baseUnit: 'pieces',
      fresh: false,
      canBeFrozen: true,
      freezerMode: 'loose',
      thawDaysAhead: null,
      isProtein: false,
      proteinFamilyId: null
    }
  ]
  return {
    storeCategories,
    proteinFamilies,
    ingredients
  }
}

function problem(status: number, title: string, detail: string) {
  return Response.json(
    {
      status,
      title,
      detail
    },
    {
      status,
      headers: {
        'Content-Type': 'application/problem+json'
      }
    }
  )
}

function sameName(a: string, b: string) {
  return (
    a.trim().localeCompare(b.trim(), 'sv', {
      sensitivity: 'accent'
    }) === 0
  )
}

/** A 422 when a protein has no known family, the way the backend checks it. */
function invalidProtein(
  body: IngredientInput,
  families: ProteinFamily[]
): Response | undefined {
  if (!body.isProtein) {
    return body.proteinFamilyId === null
      ? undefined
      : problem(
          422,
          'Unprocessable Entity',
          'proteinFamilyId must be null unless isProtein'
        )
  }
  if (!families.some((f) => f.id === body.proteinFamilyId)) {
    return problem(
      422,
      'Unprocessable Entity',
      'A protein needs an existing proteinFamilyId'
    )
  }
  return undefined
}

/** Checks a family's name and emoji, or returns the 4xx to answer with. */
function invalidFamily(
  body: ProteinFamilyInput,
  families: ProteinFamily[],
  id?: string
): Response | undefined {
  const name = body.name?.trim() ?? ''
  if (!name) return problem(422, 'Unprocessable Entity', 'name is required')
  if (!body.emoji?.trim()) {
    return problem(422, 'Unprocessable Entity', 'emoji is required')
  }
  if (families.some((f) => f.id !== id && sameName(f.name, name))) {
    return problem(
      409,
      'Conflict',
      `A protein family named ${name} already exists`
    )
  }
  return undefined
}

/**
 * Answers the ingredient, store category and protein family requests from
 * memory. Returns
 * undefined for any other request, so the caller can pass it on.
 */
export function createMockHandler(data: MockData = seedData()) {
  let nextId = 1
  const newId = (prefix: string) => `${prefix}-mock-${nextId++}`

  return async (request: Request): Promise<Response | undefined> => {
    const { pathname } = new URL(request.url)
    const method = request.method.toUpperCase()

    if (pathname === '/api/v1/store-categories') {
      if (method === 'GET') return Response.json(data.storeCategories)
      if (method === 'POST') {
        const body = (await request.json()) as StoreCategoryInput
        const name = body.name?.trim() ?? ''
        if (!name) {
          return problem(422, 'Unprocessable Entity', 'name is required')
        }
        if (data.storeCategories.some((c) => sameName(c.name, name))) {
          return problem(
            409,
            'Conflict',
            `A store category named ${name} already exists`
          )
        }
        const category = {
          id: newId('cat'),
          name
        }
        data.storeCategories.push(category)
        return Response.json(category, {
          status: 201
        })
      }
    }

    if (pathname === '/api/v1/protein-families') {
      if (method === 'GET') return Response.json(data.proteinFamilies)
      if (method === 'POST') {
        const body = (await request.json()) as ProteinFamilyInput
        const invalid = invalidFamily(body, data.proteinFamilies)
        if (invalid) return invalid
        const family = {
          id: newId('fam'),
          name: body.name.trim(),
          emoji: body.emoji.trim()
        }
        data.proteinFamilies.push(family)
        return Response.json(family, {
          status: 201
        })
      }
    }

    const familyMatch = pathname.match(/^\/api\/v1\/protein-families\/([^/]+)$/)
    if (familyMatch && method === 'PUT') {
      const id = decodeURIComponent(familyMatch[1])
      const index = data.proteinFamilies.findIndex((f) => f.id === id)
      if (index === -1) {
        return problem(404, 'Not Found', `No protein family ${id}`)
      }
      const body = (await request.json()) as ProteinFamilyInput
      const invalid = invalidFamily(body, data.proteinFamilies, id)
      if (invalid) return invalid
      const family = {
        id,
        name: body.name.trim(),
        emoji: body.emoji.trim()
      }
      data.proteinFamilies[index] = family
      return Response.json(family)
    }

    if (pathname === '/api/v1/ingredients') {
      if (method === 'GET') return Response.json(data.ingredients)
      if (method === 'POST') {
        const body = (await request.json()) as IngredientInput
        const invalid = invalidProtein(body, data.proteinFamilies)
        if (invalid) return invalid
        if (data.ingredients.some((i) => sameName(i.name, body.name))) {
          return problem(
            409,
            'Conflict',
            `An ingredient named ${body.name} already exists`
          )
        }
        const ingredient = {
          ...body,
          id: newId('ing')
        }
        data.ingredients.push(ingredient)
        return Response.json(ingredient, {
          status: 201
        })
      }
    }

    const match = pathname.match(/^\/api\/v1\/ingredients\/([^/]+)$/)
    if (match && method === 'DELETE') {
      const id = decodeURIComponent(match[1])
      const index = data.ingredients.findIndex((i) => i.id === id)
      if (index === -1) {
        return problem(404, 'Not Found', `No ingredient ${id}`)
      }
      data.ingredients.splice(index, 1)
      return new Response(null, {
        status: 204
      })
    }
    if (match && method === 'PUT') {
      const id = decodeURIComponent(match[1])
      const index = data.ingredients.findIndex((i) => i.id === id)
      if (index === -1) {
        return problem(404, 'Not Found', `No ingredient ${id}`)
      }
      const body = (await request.json()) as IngredientInput
      const invalid = invalidProtein(body, data.proteinFamilies)
      if (invalid) return invalid
      if (
        data.ingredients.some((i) => i.id !== id && sameName(i.name, body.name))
      ) {
        return problem(
          409,
          'Conflict',
          `An ingredient named ${body.name} already exists`
        )
      }
      const ingredient = {
        ...body,
        id
      }
      data.ingredients[index] = ingredient
      return Response.json(ingredient)
    }

    return undefined
  }
}
