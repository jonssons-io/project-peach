import type { Recipe, UnusedIngredient } from '@/api/generated/types.gen'

// What no recipe uses (#384, #391), as the backend works it out on read. Only
// the mock uses this: the app shows the `unused` fields the API answers.

/** The side recipes no main has among its sides, A–Ö. */
export function unusedSides(recipes: Recipe[]): Recipe[] {
  const served = new Set(
    recipes.flatMap((recipe) =>
      recipe.sides.flatMap((side) =>
        side.kind === 'recipe'
          ? [
              side.recipeId
            ]
          : []
      )
    )
  )
  return recipes
    .filter((recipe) => recipe.isSide && !served.has(recipe.id))
    .sort((a, b) => a.name.localeCompare(b.name, 'sv'))
}

/**
 * An ingredient's `unused`: null when a main has it in its lines or as a plain
 * side, or has a side recipe with it.
 */
export function unusedIngredient(
  recipes: Recipe[],
  ingredientId: string
): UnusedIngredient | null {
  const unused = unusedSides(recipes)
  const has = (recipe: Recipe) =>
    recipe.lines.some((line) => line.ingredientId === ingredientId)
  const used = recipes.some(
    (recipe) =>
      !unused.includes(recipe) &&
      (has(recipe) ||
        recipe.sides.some(
          (side) =>
            side.kind === 'ingredient' && side.ingredientId === ingredientId
        ))
  )
  return used
    ? null
    : {
        sides: unused.filter(has).map(({ id, name }) => ({
          recipeId: id,
          name
        }))
      }
}

const PATHS =
  /^\/api\/v1\/(recipes|ingredients|freezer-packs)(\/[0-9a-f-]{36})?$/

/**
 * Fills in `unused` in a recipe, ingredient or freezer pack answer, from the
 * household's recipes as they are now. Other answers are passed on.
 */
export async function withUnused(
  request: Request,
  response: Response,
  recipes: Recipe[]
): Promise<Response> {
  const match = new URL(request.url).pathname.match(PATHS)
  if (!match || !response.ok || response.status === 204) return response
  const [, kind, id] = match
  // One pack has no such field, only its group in the list.
  if (kind === 'freezer-packs' && (id || request.method !== 'GET')) {
    return response
  }
  const sides = unusedSides(recipes).map((side) => side.id)
  const fill = (item: { id: string; ingredientId?: string }) => ({
    ...item,
    unused:
      kind === 'recipes'
        ? sides.includes(item.id)
        : unusedIngredient(recipes, item.ingredientId ?? item.id)
  })
  const body = await response.json()
  return Response.json(Array.isArray(body) ? body.map(fill) : fill(body), {
    status: response.status
  })
}
