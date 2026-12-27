// An in-memory stand-in for the ingredient, store category and protein family
// endpoints (#44's and #46's contracts). It is loaded only
// when VITE_MOCK_API=true (see src/api/mocks.ts). Data lives for the page's
// lifetime and resets on reload.

import type {
  ProblemCode,
  StoreCategoryOrderInput
} from '@/api/generated/types.gen'
import {
  CAT_CHARK,
  CAT_FRUKT,
  CAT_MEJERI,
  CAT_SKAFFERI,
  FAM_FLASK,
  FAM_KYCKLING,
  FAM_NOT,
  ING_BACON,
  ING_BROCCOLI,
  ING_FLASKFILE,
  ING_GRADDE,
  ING_NOTFARS,
  ING_TORTILLA
} from '@/api/mock-ids'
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
      id: CAT_CHARK,
      name: 'Chark'
    },
    {
      id: CAT_FRUKT,
      name: 'Frukt och grönt'
    },
    {
      id: CAT_MEJERI,
      name: 'Mejeri'
    },
    {
      id: CAT_SKAFFERI,
      name: 'Skafferi'
    }
  ]
  const proteinFamilies: ProteinFamily[] = [
    {
      id: FAM_FLASK,
      name: 'Fläsk',
      emoji: '🐷'
    },
    {
      id: FAM_KYCKLING,
      name: 'Kyckling',
      emoji: '🐔'
    },
    {
      id: FAM_NOT,
      name: 'Nöt',
      emoji: '🐮'
    }
  ]
  const ingredients: Ingredient[] = [
    {
      unused: null,
      id: ING_BACON,
      name: 'Bacon',
      storeCategoryId: CAT_CHARK,
      baseUnit: 'g',
      fresh: false,
      canBeFrozen: true,
      freezerMode: 'wholePack',
      thawDaysAhead: 1,
      isProtein: true,
      proteinFamilyId: FAM_FLASK
    },
    {
      unused: null,
      id: ING_FLASKFILE,
      name: 'Fläskfilé',
      storeCategoryId: CAT_CHARK,
      baseUnit: 'g',
      fresh: false,
      canBeFrozen: true,
      freezerMode: 'wholePack',
      thawDaysAhead: 1,
      isProtein: true,
      proteinFamilyId: FAM_FLASK
    },
    {
      unused: null,
      id: ING_NOTFARS,
      name: 'Nötfärs',
      storeCategoryId: CAT_CHARK,
      baseUnit: 'g',
      fresh: false,
      canBeFrozen: true,
      freezerMode: 'wholePack',
      thawDaysAhead: 1,
      isProtein: true,
      proteinFamilyId: FAM_NOT
    },
    {
      unused: null,
      id: ING_BROCCOLI,
      name: 'Broccoli',
      storeCategoryId: CAT_FRUKT,
      baseUnit: 'g',
      fresh: true,
      canBeFrozen: false,
      freezerMode: null,
      thawDaysAhead: null,
      isProtein: false,
      proteinFamilyId: null
    },
    {
      unused: null,
      id: ING_GRADDE,
      name: 'Grädde',
      storeCategoryId: CAT_MEJERI,
      baseUnit: 'ml',
      fresh: true,
      canBeFrozen: false,
      freezerMode: null,
      thawDaysAhead: null,
      isProtein: false,
      proteinFamilyId: null
    },
    {
      unused: null,
      id: ING_TORTILLA,
      name: 'Tortillabröd',
      storeCategoryId: CAT_SKAFFERI,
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

function problem(
  status: number,
  title: string,
  detail: string,
  code?: ProblemCode
) {
  return Response.json(
    {
      status,
      title,
      detail,
      code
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
 * A 422 when both flags are set: an ingredient is perishable, freezable or
 * neither (#211). The backend checks it before every other rule.
 */
function freshAndFreezable(body: IngredientInput): Response | undefined {
  return body.fresh && body.canBeFrozen
    ? problem(
        422,
        'Unprocessable Entity',
        "An ingredient can't be both fresh and canBeFrozen",
        'freshAndFreezable'
      )
    : undefined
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
      `A protein family named ${name} already exists`,
      'duplicateName'
    )
  }
  return undefined
}

type MockOptions = {
  /**
   * True when something in the household uses the ingredient (a recipe or a
   * freezer pack), so removing it answers 409 like the real API.
   */
  inUse?: (ingredientId: string) => boolean
  /**
   * The recipes with the ingredient on a line, or as a side with an amount
   * (#337), and its freezer packs. Like the real API, its
   * base unit can't change while either uses it, nor can it stop being
   * freezable while it has packs (409).
   */
  usage?: (ingredientId: string) => {
    recipeLines: number
    packs: number
  }
}

/**
 * Answers the ingredient, store category and protein family requests from
 * memory. New records get UUIDs, like the real API's. Returns undefined for
 * any other request, so the caller can pass it on.
 */
export function createMockHandler(
  data: MockData = seedData(),
  {
    inUse = () => false,
    usage = () => ({
      recipeLines: 0,
      packs: 0
    })
  }: MockOptions = {}
) {
  const newId = () => crypto.randomUUID()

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
            `A store category named ${name} already exists`,
            'duplicateName'
          )
        }
        const category = {
          id: newId(),
          name
        }
        data.storeCategories.push(category)
        return Response.json(category, {
          status: 201
        })
      }
    }

    // The household's store order (updateStoreCategoryOrder). Every
    // category once, or 422.
    if (pathname === '/api/v1/store-categories/order' && method === 'PUT') {
      const body = (await request.json()) as Partial<StoreCategoryOrderInput>
      const ids: unknown[] = Array.isArray(body.ids) ? body.ids : []
      const byId = new Map(
        data.storeCategories.map((c) => [
          c.id,
          c
        ])
      )
      if (
        ids.length !== byId.size ||
        new Set(ids).size !== ids.length ||
        ids.some((id) => typeof id !== 'string' || !byId.has(id))
      ) {
        return problem(
          422,
          'Unprocessable Entity',
          'ids must list every store category of the household once'
        )
      }
      // In place: other mocks share the array.
      data.storeCategories.splice(
        0,
        data.storeCategories.length,
        ...ids.map((id) => byId.get(id as string) as StoreCategory)
      )
      return Response.json(data.storeCategories)
    }

    const categoryMatch = pathname.match(
      /^\/api\/v1\/store-categories\/([^/]+)$/
    )
    if (categoryMatch && method === 'PUT') {
      const id = decodeURIComponent(categoryMatch[1])
      const index = data.storeCategories.findIndex((c) => c.id === id)
      if (index === -1) {
        return problem(404, 'Not Found', `No store category ${id}`)
      }
      const body = (await request.json()) as StoreCategoryInput
      const name = body.name?.trim() ?? ''
      if (!name) {
        return problem(422, 'Unprocessable Entity', 'name is required')
      }
      if (
        data.storeCategories.some((c) => c.id !== id && sameName(c.name, name))
      ) {
        return problem(
          409,
          'Conflict',
          `A store category named ${name} already exists`,
          'duplicateName'
        )
      }
      const category = {
        id,
        name
      }
      data.storeCategories[index] = category
      return Response.json(category)
    }

    if (pathname === '/api/v1/protein-families') {
      if (method === 'GET') return Response.json(data.proteinFamilies)
      if (method === 'POST') {
        const body = (await request.json()) as ProteinFamilyInput
        const invalid = invalidFamily(body, data.proteinFamilies)
        if (invalid) return invalid
        const family = {
          id: newId(),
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
        const invalid =
          freshAndFreezable(body) ?? invalidProtein(body, data.proteinFamilies)
        if (invalid) return invalid
        if (data.ingredients.some((i) => sameName(i.name, body.name))) {
          return problem(
            409,
            'Conflict',
            `An ingredient named ${body.name} already exists`,
            'duplicateName'
          )
        }
        const ingredient = {
          ...body,
          id: newId(),
          unused: null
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
      if (inUse(id)) {
        return problem(
          409,
          'Conflict',
          `${data.ingredients[index].name} is in use and can't be removed`,
          'inUse'
        )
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
      const invalid =
        freshAndFreezable(body) ?? invalidProtein(body, data.proteinFamilies)
      if (invalid) return invalid
      // The backend's order: freezing, then the unit, then the name.
      const current = data.ingredients[index]
      const uses = usage(id)
      if (current.canBeFrozen && !body.canBeFrozen && uses.packs > 0) {
        return problem(
          409,
          'Conflict',
          `${current.name} has packs in the freezer and must stay freezable`,
          'frozenInUse'
        )
      }
      if (
        current.baseUnit !== body.baseUnit &&
        uses.recipeLines + uses.packs > 0
      ) {
        return problem(
          409,
          'Conflict',
          `${current.name}'s base unit is used by recipe lines or freezer packs`,
          'unitInUse'
        )
      }
      if (
        data.ingredients.some((i) => i.id !== id && sameName(i.name, body.name))
      ) {
        return problem(
          409,
          'Conflict',
          `An ingredient named ${body.name} already exists`,
          'duplicateName'
        )
      }
      const ingredient = {
        ...body,
        id,
        unused: null
      }
      data.ingredients[index] = ingredient
      return Response.json(ingredient)
    }

    return undefined
  }
}
