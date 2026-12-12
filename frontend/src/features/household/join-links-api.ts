// Join links (#148, contract in #181). A household makes a link, the partner
// opens it and joins. A link works for 7 days and once; a new one replaces
// the old one.
//
// The token is a secret: only `createJoinLink` ever answers with it, and it
// travels in request bodies, never in an API path. The app's own link carries
// it in the fragment (`/join#<token>`), which browsers never send to a server.
import { queryOptions } from '@tanstack/react-query'
import * as sdk from '@/api/generated/sdk.gen'
import type {
  JoinedHousehold,
  JoinLink,
  JoinLinkPreview,
  NewJoinLink
} from '@/api/generated/types.gen'
import { problemStatus } from '@/api/problem'

export type { JoinedHousehold, JoinLink, JoinLinkPreview, NewJoinLink }

/** The address to share: `<app>/join#<token>`. */
export function joinUrl(token: string, origin = window.location.origin) {
  return `${origin}/join#${encodeURIComponent(token)}`
}

/**
 * Whether an error means the link doesn't work: unknown, expired, used or
 * turned off (404), or not even shaped like a token (422, e.g. too long).
 */
export function isLinkGone(error: unknown): boolean {
  const status = problemStatus(error)
  return status === 404 || status === 422
}

/**
 * When the household's current link stops working, or null when it has none
 * that works. The token isn't in it: it's only shown right after creating.
 */
export async function getJoinLink(): Promise<JoinLink | null> {
  try {
    const { data } = await sdk.getJoinLink({
      throwOnError: true
    })
    return data
  } catch (error) {
    if (problemStatus(error) === 404) return null
    throw error
  }
}

/** A new link for the household, with its token. The old one stops working. */
export async function createJoinLink(): Promise<NewJoinLink> {
  const { data } = await sdk.createJoinLink({
    throwOnError: true
  })
  return data
}

export async function deleteJoinLink(): Promise<void> {
  await sdk.deleteJoinLink({
    throwOnError: true
  })
}

/** Which household a link joins, or null when it doesn't work (any more). */
export async function previewJoinLink(
  token: string
): Promise<JoinLinkPreview | null> {
  try {
    const { data } = await sdk.previewJoinLink({
      body: {
        token
      },
      throwOnError: true
    })
    return data
  } catch (error) {
    if (isLinkGone(error)) return null
    throw error
  }
}

/** Joins the link's household. 404 or 422 when the link doesn't work. */
export async function acceptJoinLink(token: string): Promise<JoinedHousehold> {
  const { data } = await sdk.acceptJoinLink({
    body: {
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

/**
 * The link this browser made, with its token, kept in memory only (household
 * queries aren't saved offline). The server never sends the token again, so
 * it's set from `createJoinLink`'s answer and never fetched.
 */
export const madeJoinLinkKey = [
  'household',
  'join-link-made'
] as const

export const joinLinkPreviewQueryOptions = (token: string) =>
  queryOptions({
    queryKey: [
      'join-links',
      'preview',
      token
    ],
    queryFn: () => previewJoinLink(token),
    retry: false
  })
