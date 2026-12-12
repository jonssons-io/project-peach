// A stand-in for the join-link endpoints until the backend (#178) serves
// them. TODO(#178): delete once the backend is live. Loaded only when
// VITE_MOCK_API=true (see src/api/mocks.ts).
//
// The mock can't add anyone to a Clerk organization, so accepting a link
// answers with the household that made it and changes nothing in Clerk. That
// lets the flow be clicked through in one browser without deleting anything.
// `/join#demo` is a link to a made-up household, to see the join question.
// The link is kept in localStorage, so every household in the browser shares
// it, and it's stamped with the Clerk household active when it was made.

const STORAGE_KEY = 'peach.mock.join-link'
const DAY_MS = 24 * 60 * 60 * 1000

type StoredLink = {
  token: string
  expiresAt: string
  organizationId: string
  householdName: string
}

function activeHousehold() {
  const organization = (
    window as {
      Clerk?: {
        organization?: {
          id: string
          name: string
        } | null
      }
    }
  ).Clerk?.organization
  return {
    organizationId: organization?.id ?? 'org_mock',
    householdName: organization?.name ?? 'Testhushållet'
  }
}

function readLink(): StoredLink | null {
  try {
    const link = JSON.parse(
      localStorage.getItem(STORAGE_KEY) ?? 'null'
    ) as StoredLink | null
    if (!link || new Date(link.expiresAt).getTime() < Date.now()) return null
    return link
  } catch {
    return null
  }
}

const problem = (status: 404 | 422, title: string, detail: string) =>
  Response.json(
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

const notFound = () => problem(404, 'Not Found', 'No such join link.')

/** The `{token}` body of preview and accept, or a 422 answer. */
async function readToken(request: Request): Promise<string | Response> {
  const body = (await request.json().catch(() => null)) as {
    token?: unknown
  } | null
  const token = body?.token
  if (typeof token !== 'string' || token.length < 1 || token.length > 200) {
    return problem(422, 'Unprocessable Content', 'token: 1 to 200 characters.')
  }
  return token
}

export function createJoinLinkMockHandler() {
  return async (request: Request): Promise<Response | undefined> => {
    const { pathname } = new URL(request.url)
    const method = request.method.toUpperCase()

    if (pathname === '/api/v1/household/join-link') {
      if (method === 'GET') {
        const link = readLink()
        // Never the token: only the answer to POST has it.
        return link
          ? Response.json({
              expiresAt: link.expiresAt
            })
          : notFound()
      }
      if (method === 'POST') {
        const link: StoredLink = {
          token: crypto.randomUUID().replaceAll('-', ''),
          expiresAt: new Date(Date.now() + 7 * DAY_MS).toISOString(),
          ...activeHousehold()
        }
        localStorage.setItem(STORAGE_KEY, JSON.stringify(link))
        return Response.json(
          {
            token: link.token,
            expiresAt: link.expiresAt
          },
          {
            status: 201
          }
        )
      }
      if (method === 'DELETE') {
        localStorage.removeItem(STORAGE_KEY)
        return new Response(null, {
          status: 204
        })
      }
      return undefined
    }

    const action = pathname.match(
      /^\/api\/v1\/join-links\/(preview|accept)$/
    )?.[1]
    if (!action || method !== 'POST') return undefined
    const token = await readToken(request)
    if (token instanceof Response) return token
    // `/join#demo` shows the question for a household you're not in.
    // Accepting it answers 404, so nothing is ever left or deleted.
    const link: StoredLink | null =
      token === 'demo'
        ? {
            token: 'demo',
            expiresAt: new Date(Date.now() + DAY_MS).toISOString(),
            organizationId: 'org_demo',
            householdName: 'Demohushållet'
          }
        : readLink()
    if (!link || link.token !== token) return notFound()
    if (action === 'preview') {
      return Response.json({
        organizationId: link.organizationId,
        householdName: link.householdName,
        expiresAt: link.expiresAt
      })
    }
    if (link.token === 'demo') return notFound()
    return Response.json({
      organizationId: link.organizationId,
      householdName: link.householdName
    })
  }
}
