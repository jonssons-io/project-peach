// TODO(#341): delete this file and its call in mocks.ts once the plan mock
// knows leftovers per side (#341). Until then a leftovers day eats all of its
// cooking day's sides, so this adds the `leftovers` the contract requires.

type Json = Record<string, unknown>

/** The answer with `leftovers` on each side of its planned dinners. */
export async function withSideLeftovers(response: Response): Promise<Response> {
  if (!response.headers.get('Content-Type')?.includes('json')) return response
  return new Response(JSON.stringify(filled(await response.json())), {
    status: response.status,
    headers: response.headers
  })
}

function filled(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(filled)
  if (typeof value !== 'object' || value === null) return value
  const object: Json = Object.fromEntries(
    Object.entries(value).map(([key, field]) => [
      key,
      filled(field)
    ])
  )
  // A planned dinner.
  if ('leftoversOf' in object && Array.isArray(object.sides)) {
    return {
      ...object,
      sides: object.sides.map((side: Json) => ({
        ...side,
        leftovers: Boolean(object.leftoversOf)
      }))
    }
  }
  return object
}
