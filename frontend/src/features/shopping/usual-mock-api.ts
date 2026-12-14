// An in-memory stand-in for the usual item endpoints (#242's contract),
// loaded only when VITE_MOCK_API=true (see src/api/mocks.ts), so Handla can
// be tried without a backend. Data lives for the page's lifetime.
// TODO: delete with the mocks once the backend serves everything.
import { CAT_HYGIENE, CAT_MEJERI, CAT_SKAFFERI } from '@/api/mock-ids'
import type { UsualItem, UsualItemInput } from './usual-api'
import { sameUsualName, sortUsualItems } from './usual-api'

export function seedUsualItems(): UsualItem[] {
  return [
    {
      id: '5b0c1a3e-8d24-4f6a-9c11-7e2a4d6b8f01',
      name: 'Kaffe',
      storeCategoryId: CAT_SKAFFERI,
      unit: 'g'
    },
    {
      id: '5b0c1a3e-8d24-4f6a-9c11-7e2a4d6b8f02',
      name: 'Toalettpapper',
      storeCategoryId: CAT_HYGIENE,
      unit: 'pieces'
    },
    {
      id: '5b0c1a3e-8d24-4f6a-9c11-7e2a4d6b8f03',
      name: 'Mjölk',
      storeCategoryId: CAT_MEJERI,
      unit: 'ml'
    },
    {
      id: '5b0c1a3e-8d24-4f6a-9c11-7e2a4d6b8f04',
      name: 'Diskmedel',
      storeCategoryId: null,
      unit: null
    }
  ]
}

function problem(status: number, title: string, code?: string) {
  return Response.json(
    {
      status,
      title,
      ...(code
        ? {
            code
          }
        : {})
    },
    {
      status,
      headers: {
        'Content-Type': 'application/problem+json'
      }
    }
  )
}

const ITEM = /^\/api\/v1\/usual-items\/([^/]+)$/

export function createUsualItemMockHandler(
  items: UsualItem[] = seedUsualItems(),
  categoryIds: () => string[] = () => []
) {
  const unknownCategory = (id: string | null) =>
    id !== null && categoryIds().length > 0 && !categoryIds().includes(id)

  const unknownUnit = (unit: unknown) =>
    unit != null &&
    ![
      'g',
      'ml',
      'pieces'
    ].includes(unit as string)

  return async (request: Request): Promise<Response | undefined> => {
    const { pathname } = new URL(request.url)
    const method = request.method.toUpperCase()

    if (pathname === '/api/v1/usual-items') {
      if (method === 'GET') return Response.json(sortUsualItems(items))
      if (method === 'POST') {
        const body = (await request.json()) as UsualItem
        const existing = items.find((item) => item.id === body.id)
        if (existing) return Response.json(existing)
        const name = body.name?.trim() ?? ''
        if (name === '' || name.length > 100) return problem(400, 'Bad Request')
        if (unknownCategory(body.storeCategoryId) || unknownUnit(body.unit)) {
          return problem(422, 'Unprocessable Content')
        }
        if (items.some((item) => sameUsualName(item.name, name))) {
          return problem(409, 'Conflict', 'duplicateName')
        }
        const created: UsualItem = {
          id: body.id,
          name,
          storeCategoryId: body.storeCategoryId ?? null,
          unit: body.unit ?? null
        }
        items.push(created)
        return Response.json(created, {
          status: 201
        })
      }
      return undefined
    }

    const match = pathname.match(ITEM)
    if (!match) return undefined
    const id = decodeURIComponent(match[1])
    const index = items.findIndex((item) => item.id === id)
    if (method === 'PUT') {
      if (index < 0) return problem(404, 'Not Found')
      const body = (await request.json()) as UsualItemInput
      const name = body.name?.trim() ?? ''
      if (name === '' || name.length > 100) return problem(400, 'Bad Request')
      if (unknownCategory(body.storeCategoryId) || unknownUnit(body.unit)) {
        return problem(422, 'Unprocessable Content')
      }
      if (
        items.some((item) => item.id !== id && sameUsualName(item.name, name))
      ) {
        return problem(409, 'Conflict', 'duplicateName')
      }
      items[index] = {
        id,
        name,
        storeCategoryId: body.storeCategoryId ?? null,
        unit: body.unit ?? null
      }
      return Response.json(items[index])
    }
    if (method === 'DELETE') {
      if (index < 0) return problem(404, 'Not Found')
      items.splice(index, 1)
      return new Response(null, {
        status: 204
      })
    }
    return undefined
  }
}
