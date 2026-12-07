// PROVISIONAL (#45): an in-memory stand-in for the ingredient and store
// category endpoints until the backend (#44) serves them. It is loaded only
// when VITE_MOCK_API=true (see src/api/mocks.ts). Data lives for the page's
// lifetime and resets on reload.
import type {
  Ingredient,
  IngredientInput,
  StoreCategory,
  StoreCategoryInput
} from './api'

type MockData = {
  storeCategories: StoreCategory[]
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
  const ingredients: Ingredient[] = [
    {
      id: 'ing-bacon',
      name: 'Bacon',
      storeCategoryId: 'cat-chark',
      baseUnit: 'g',
      fresh: true,
      canBeFrozen: true,
      freezerMode: 'wholePack',
      thawDaysAhead: 1
    },
    {
      id: 'ing-flaskfile',
      name: 'Fläskfilé',
      storeCategoryId: 'cat-chark',
      baseUnit: 'g',
      fresh: true,
      canBeFrozen: true,
      freezerMode: 'wholePack',
      thawDaysAhead: 1
    },
    {
      id: 'ing-broccoli',
      name: 'Broccoli',
      storeCategoryId: 'cat-frukt',
      baseUnit: 'g',
      fresh: true,
      canBeFrozen: false,
      freezerMode: null,
      thawDaysAhead: null
    },
    {
      id: 'ing-gradde',
      name: 'Grädde',
      storeCategoryId: 'cat-mejeri',
      baseUnit: 'ml',
      fresh: true,
      canBeFrozen: false,
      freezerMode: null,
      thawDaysAhead: null
    },
    {
      id: 'ing-tortilla',
      name: 'Tortillabröd',
      storeCategoryId: 'cat-skafferi',
      baseUnit: 'pieces',
      fresh: false,
      canBeFrozen: true,
      freezerMode: 'loose',
      thawDaysAhead: null
    }
  ]
  return {
    storeCategories,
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

/**
 * Answers the ingredient and store category requests from memory. Returns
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

    if (pathname === '/api/v1/ingredients') {
      if (method === 'GET') return Response.json(data.ingredients)
      if (method === 'POST') {
        const body = (await request.json()) as IngredientInput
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
