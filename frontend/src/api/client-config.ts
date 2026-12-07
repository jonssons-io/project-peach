import { client } from '@/api/generated/client.gen'

/**
 * The backend's origin, e.g. the public Cloudflare tunnel hostname. Paths in
 * the OpenAPI spec already include `/api/v1`, so this is the origin only.
 */
export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''

/** Points the generated REST client at the backend. Call once at startup. */
export function configureApiClient(): void {
  client.setConfig({
    baseUrl: API_BASE_URL
  })
}
