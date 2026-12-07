import { getToken } from '@clerk/react'
import { client } from '@/api/generated/client.gen'

/**
 * The backend's origin, e.g. the public Cloudflare tunnel hostname. Paths in
 * the OpenAPI spec already include `/api/v1`, so this is the origin only.
 */
export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''

/**
 * The Clerk session token for the signed-in user. It carries the active
 * organization (the household), which the backend scopes all data to.
 */
export async function clerkSessionToken(): Promise<string | undefined> {
  return (await getToken()) ?? undefined
}

/**
 * Points the generated REST client at the backend. Call once at startup.
 * Every operation the spec marks with bearer security gets
 * `Authorization: Bearer <Clerk session token>`.
 */
export function configureApiClient(): void {
  client.setConfig({
    baseUrl: API_BASE_URL,
    auth: clerkSessionToken
  })
}
