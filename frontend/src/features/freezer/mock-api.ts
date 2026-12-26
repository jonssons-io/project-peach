// An in-memory stand-in for the freezer pack endpoints (#54's contract, PR
// #130). The backend serves them, but the dev mock keeps them so the plan
// mock can assign packs to dinners from the same list (#69). It is loaded
// only when VITE_MOCK_API=true (see src/api/mocks.ts). Data lives for the
// page's lifetime and resets on reload.
// TODO: delete with the mocks once the backend serves everything.

import {
  ING_BACON,
  ING_FLASKFILE,
  ING_TORTILLA,
  PACK_BACON_1,
  PACK_BACON_2,
  PACK_BACON_3,
  PACK_FLASKFILE_1,
  PACK_FLASKFILE_2,
  PACK_TORTILLA_1,
  PACK_TORTILLA_2
} from '@/api/mock-ids'
import type { Ingredient } from '@/features/ingredients/api'
import type { FreezerPack, FreezerPackGroup, FreezerPackInput } from './api'
import { daysAgoIso, todayIso } from './labels'

/** The contract's largest pack size (`PackSize`). */
const MAX_SIZE = 100_000

export function seedPacks(today = new Date()): FreezerPack[] {
  return [
    {
      id: PACK_FLASKFILE_1,
      ingredientId: ING_FLASKFILE,
      size: 600,
      addedOn: daysAgoIso(38, today),
      heldAmount: 0
    },
    {
      id: PACK_FLASKFILE_2,
      ingredientId: ING_FLASKFILE,
      size: 450,
      addedOn: daysAgoIso(9, today),
      heldAmount: 0
    },
    {
      id: PACK_BACON_1,
      ingredientId: ING_BACON,
      size: 140,
      addedOn: daysAgoIso(3, today),
      heldAmount: 0
    },
    {
      id: PACK_BACON_2,
      ingredientId: ING_BACON,
      size: 140,
      addedOn: daysAgoIso(20, today),
      heldAmount: 0
    },
    {
      id: PACK_BACON_3,
      ingredientId: ING_BACON,
      size: 140,
      addedOn: daysAgoIso(1, today),
      heldAmount: 0
    },
    {
      id: PACK_TORTILLA_2,
      ingredientId: ING_TORTILLA,
      size: 6,
      addedOn: daysAgoIso(12, today),
      heldAmount: 0
    },
    {
      id: PACK_TORTILLA_1,
      ingredientId: ING_TORTILLA,
      size: 8,
      addedOn: daysAgoIso(70, today),
      heldAmount: 0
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
    return problem(
      422,
      'Unprocessable Entity',
      "ingredientId is not one of the household's ingredients."
    )
  }
  if (!ingredient.canBeFrozen) {
    return problem(
      422,
      'Unprocessable Entity',
      `${ingredient.name} can't be frozen: canBeFrozen is false.`
    )
  }
  if (!Number.isInteger(body.size) || body.size < 1 || body.size > MAX_SIZE) {
    return problem(
      422,
      'Unprocessable Entity',
      `size must be a whole number from 1 to ${MAX_SIZE}`
    )
  }
  return undefined
}

/**
 * The stash as the list shows it (#20): `packs` hold each pack as it was
 * added; what the active plan holds is taken out of `size` and reported as
 * `heldAmount`, and a pack with nothing left is not listed.
 */
function shown(packs: FreezerPack[], held: Map<string, number>): FreezerPack[] {
  return packs.flatMap((pack) => {
    const heldAmount = Math.min(held.get(pack.id) ?? 0, pack.size)
    return pack.size - heldAmount > 0
      ? [
          {
            ...pack,
            size: pack.size - heldAmount,
            heldAmount
          }
        ]
      : []
  })
}

const collator = new Intl.Collator('sv')

/**
 * Packs grouped per ingredient, like the backend: groups by ingredient name
 * A–Ö, each group oldest first (packs added the same day in the order they
 * were added; the sort is stable and `packs` is in that order).
 */
function group(
  packs: FreezerPack[],
  ingredients: Ingredient[]
): FreezerPackGroup[] {
  const groups = new Map<string, FreezerPack[]>()
  for (const pack of packs) {
    groups.set(pack.ingredientId, [
      ...(groups.get(pack.ingredientId) ?? []),
      pack
    ])
  }
  const name = (id: string) => ingredients.find((i) => i.id === id)?.name ?? ''
  return [
    ...groups
  ]
    .map(([ingredientId, list]) => ({
      ingredientId,
      unused: null,
      packs: list.sort((a, b) => a.addedOn.localeCompare(b.addedOn))
    }))
    .sort((a, b) =>
      collator.compare(name(a.ingredientId), name(b.ingredientId))
    )
}

/**
 * Answers the freezer pack requests from memory. `ingredients` reads the
 * ingredient mock's current list, to refuse ingredients that can't be
 * frozen. Returns undefined for any other request, so the caller can pass
 * it on.
 */
export function createFreezerMockHandler(
  ingredients: () => Ingredient[],
  packs: FreezerPack[] = seedPacks(),
  /** What the active plan holds of each pack, by pack id (#20). */
  held: () => Map<string, number> = () => new Map()
) {
  return async (request: Request): Promise<Response | undefined> => {
    const { pathname } = new URL(request.url)
    const method = request.method.toUpperCase()

    if (pathname === '/api/v1/freezer-packs') {
      if (method === 'GET') {
        return Response.json(group(shown(packs, held()), ingredients()))
      }
      if (method === 'POST') {
        const body = (await request.json()) as FreezerPackInput
        const error = invalid(body, ingredients())
        if (error) return error
        const pack = {
          ingredientId: body.ingredientId,
          size: body.size,
          id: crypto.randomUUID(),
          addedOn: todayIso(),
          heldAmount: 0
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
      if (index === -1)
        return problem(404, 'Not Found', `No freezer pack ${id}`)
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
        // `size` is what's left, so the plan's hold is added back. The day
        // keeps what it took.
        const heldNow = held().get(id) ?? 0
        const pack = {
          ...packs[index],
          ingredientId: body.ingredientId,
          size: body.size + heldNow
        }
        packs[index] = pack
        return Response.json({
          ...pack,
          size: body.size,
          heldAmount: heldNow
        })
      }
    }

    return undefined
  }
}
