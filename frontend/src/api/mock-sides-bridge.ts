// TODO(#338): delete this file and its call in mocks.ts once the recipe and
// plan mocks know several sides per dinner (#338). Until then it adds the
// fields the contract requires to what they answer: every side is varied and
// has no amount, and a dinner has at most the one side they picked.

type Json = Record<string, unknown>

/** The answer with the fields of the sides' contract filled in. */
export async function withSides(response: Response): Promise<Response> {
  if (!response.headers.get('Content-Type')?.includes('json')) return response
  return new Response(JSON.stringify(filled(await response.json())), {
    status: response.status,
    headers: response.headers
  })
}

function filled(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(filled)
  if (typeof value !== 'object' || value === null) return value
  const object = Object.fromEntries(
    Object.entries(value).map(([key, field]) => [
      key,
      filled(field)
    ])
  )
  // A recipe.
  if ('isSide' in object && Array.isArray(object.sides)) {
    return {
      ...object,
      sides: object.sides.map((side: Json) => ({
        always: false,
        ...(side.kind === 'recipe'
          ? {
              servings: null
            }
          : {
              amount: null
            }),
        ...side
      }))
    }
  }
  // A planned dinner.
  if ('side' in object && 'leftoversOf' in object) {
    return {
      ...object,
      sides: object.side
        ? [
            {
              ...planSide(object.side as Json, object.servings),
              // TODO(#341): a leftovers day has sides of its own, and makes
              // some of them. Until then it eats its cooking day's side.
              leftovers: Boolean(object.leftoversOf)
            }
          ]
        : []
    }
  }
  return object
}

function planSide(side: Json, servings: unknown): Json {
  return side.kind === 'recipe'
    ? {
        kind: 'recipe',
        recipeId: side.recipeId,
        always: false,
        servings
      }
    : {
        kind: 'ingredient',
        ingredientId: side.ingredientId,
        always: false,
        amount: null
      }
}
