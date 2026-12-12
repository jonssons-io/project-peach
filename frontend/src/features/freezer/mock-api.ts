// PROVISIONAL (#55): an in-memory stand-in for the freezer pack endpoints
// until the backend (#54) serves them. It is loaded only when
// VITE_MOCK_API=true (see src/api/mocks.ts). Data lives for the page's
// lifetime and resets on reload.

import { ING_BACON, ING_FLASKFILE, ING_TORTILLA } from '@/api/mock-ids'
import type { Ingredient } from '@/features/ingredients/api'
import type { FreezerPack, FreezerPackInput, FreezerStashGroup } from './api'
import { daysAgoIso, todayIso } from './labels'

export function seedPacks(today = new Date()): FreezerPack[] {
  return [
    {
      id: 'pack-flaskfile-1',
      ingredientId: ING_FLASKFILE,
      size: 600,
      addedOn: daysAgoIso(38, today)
    },
    {
      id: 'pack-flaskfile-2',
      ingredientId: ING_FLASKFILE,
      size: 450,
      addedOn: daysAgoIso(9, today)
    },
    {
      id: 'pack-bacon-1',
      ingredientId: ING_BACON,
      size: 140,
      addedOn: daysAgoIso(3, today)
    },
    {
      id: 'pack-bacon-2',
      ingredientId: ING_BACON,
      size: 140,
      addedOn: daysAgoIso(20, today)
    },
    {
      id: 'pack-bacon-3',
      ingredientId: ING_BACON,
      size: 140,
      addedOn: daysAgoIso(1, today)
    },
    {
      id: 'pack-tortilla-2',
      ingredientId: ING_TORTILLA,
      size: 6,
      addedOn: daysAgoIso(12, today)
    },
    {
      id: 'pack-tortilla-1',
      ingredientId: ING_TORTILLA,
      size: 8,
      addedOn: daysAgoIso(70, today)
    }
  ]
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

/** The 422 the backend gives for a body it can't accept, or undefined. */
function invalid(
  body: FreezerPackInput,
  ingredients: Ingredient[]
): Response | undefined {
  const ingredient = ingredients.find((i) => i.id === body.ingredientId)
  if (!ingredient) {
    return problem(422, 'Unprocessable Entity', 'Unknown ingredient')
  }
  if (!ingredient.canBeFrozen) {
    return problem(
      422,
      'Unprocessable Entity',
      `${ingredient.name} can't be frozen`
    )
  }
  if (!Number.isInteger(body.size) || body.size < 1) {
    return problem(422, 'Unprocessable Entity', 'size must be at least 1')
  }
  return undefined
}

/** Packs grouped per ingredient, each group oldest first. */
function group(packs: FreezerPack[]): FreezerStashGroup[] {
  const groups = new Map<string, FreezerPack[]>()
  for (const pack of packs) {
    groups.set(pack.ingredientId, [
      ...(groups.get(pack.ingredientId) ?? []),
      pack
    ])
  }
  return [
    ...groups
  ].map(([ingredientId, list]) => ({
    ingredientId,
    packs: list.sort((a, b) => a.addedOn.localeCompare(b.addedOn))
  }))
}

/**
 * Answers the freezer pack requests from memory. `ingredients` reads the
 * ingredient mock's current list, to refuse ingredients that can't be
 * frozen. Returns undefined for any other request, so the caller can pass
 * it on.
 */
export function createFreezerMockHandler(
  ingredients: () => Ingredient[],
  packs: FreezerPack[] = seedPacks()
) {
  let nextId = 1

  return async (request: Request): Promise<Response | undefined> => {
    const { pathname } = new URL(request.url)
    const method = request.method.toUpperCase()

    if (pathname === '/api/v1/freezer-packs') {
      if (method === 'GET') return Response.json(group(packs))
      if (method === 'POST') {
        const body = (await request.json()) as FreezerPackInput
        const error = invalid(body, ingredients())
        if (error) return error
        const pack = {
          ingredientId: body.ingredientId,
          size: body.size,
          id: `pack-mock-${nextId++}`,
          addedOn: todayIso()
        }
        packs.push(pack)
        return Response.json(pack, {
          status: 201
        })
      }
    }

    const match = pathname.match(/^\/api\/v1\/freezer-packs\/([^/]+)$/)
    if (match) {
      const id = decodeURIComponent(match[1])
      const index = packs.findIndex((p) => p.id === id)
      if (index === -1) return problem(404, 'Not Found', `No pack ${id}`)
      if (method === 'DELETE') {
        packs.splice(index, 1)
        return new Response(null, {
          status: 204
        })
      }
      if (method === 'PUT') {
        const body = (await request.json()) as FreezerPackInput
        const error = invalid(body, ingredients())
        if (error) return error
        // The date it was added stays as it was.
        const pack = {
          ...packs[index],
          ingredientId: body.ingredientId,
          size: body.size
        }
        packs[index] = pack
        return Response.json(pack)
      }
    }

    return undefined
  }
}
