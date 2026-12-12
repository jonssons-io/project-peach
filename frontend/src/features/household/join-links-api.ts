// PROVISIONAL (#148): join links aren't in backend/openapi/peach.yaml yet.
// These hand-written types and calls follow the contract assumed on #178.
// TODO(#178): once the contract is merged, regenerate the client and replace
// the types and calls below with the generated ones; the query options and
// mutations are what the UI imports.
//
//   GET    /api/v1/household/join-link        -> 200 JoinLink | 404
//   POST   /api/v1/household/join-link        -> 201 JoinLink (replaces it)
//   DELETE /api/v1/household/join-link        -> 204
//   GET    /api/v1/join-links/{token}         -> 200 JoinLinkPreview | 404
//   POST   /api/v1/join-links/{token}/accept  -> 200 JoinedHousehold | 404
//
// The two /join-links/{token} calls need no active household, so someone
// brand new can join without one. A link works for 7 days and once.
import { queryOptions } from '@tanstack/react-query'
import { client } from '@/api/generated/client.gen'
import { problemStatus } from '@/api/problem'

export type JoinLink = {
  token: string
  expiresAt: string
}

export type JoinLinkPreview = {
  /** The household's Clerk organization id, to spot a member's own link. */
  organizationId: string
  householdName: string
  expiresAt: string
}

export type JoinedHousehold = {
  organizationId: string
  householdName: string
}

const bearer = [
  {
    scheme: 'bearer',
    type: 'http'
  }
] as const

/** The address to share: `<app>/join/<token>`. */
export function joinUrl(token: string, origin = window.location.origin) {
  return `${origin}/join/${encodeURIComponent(token)}`
}

/** The household's current link, or null when it has none that works. */
export async function getJoinLink(): Promise<JoinLink | null> {
  try {
    const { data } = await client.get<
      {
        200: JoinLink
      },
      unknown,
      true
    >({
      security: bearer,
      url: '/api/v1/household/join-link',
      throwOnError: true
    })
    return data
  } catch (error) {
    if (problemStatus(error) === 404) return null
    throw error
  }
}

/** A new link for the household. The old one stops working. */
export async function createJoinLink(): Promise<JoinLink> {
  const { data } = await client.post<
    {
      201: JoinLink
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/household/join-link',
    throwOnError: true
  })
  return data
}

export async function deleteJoinLink(): Promise<void> {
  await client.delete({
    security: bearer,
    url: '/api/v1/household/join-link',
    throwOnError: true
  })
}

/** Which household a link joins, or null when it doesn't work (any more). */
export async function previewJoinLink(
  token: string
): Promise<JoinLinkPreview | null> {
  try {
    const { data } = await client.get<
      {
        200: JoinLinkPreview
      },
      unknown,
      true
    >({
      security: bearer,
      url: '/api/v1/join-links/{token}',
      path: {
        token
      },
      throwOnError: true
    })
    return data
  } catch (error) {
    if (problemStatus(error) === 404) return null
    throw error
  }
}

/** Joins the link's household. 404 when the link doesn't work (any more). */
export async function acceptJoinLink(token: string): Promise<JoinedHousehold> {
  const { data } = await client.post<
    {
      200: JoinedHousehold
    },
    unknown,
    true
  >({
    security: bearer,
    url: '/api/v1/join-links/{token}/accept',
    path: {
      token
    },
    throwOnError: true
  })
  return data
}

export const joinLinkQueryOptions = () =>
  queryOptions({
    queryKey: [
      'household',
      'join-link'
    ],
    queryFn: getJoinLink
  })

export const joinLinkPreviewQueryOptions = (token: string) =>
  queryOptions({
    queryKey: [
      'join-links',
      token
    ],
    queryFn: () => previewJoinLink(token),
    retry: false
  })
