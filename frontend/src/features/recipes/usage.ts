import { useQuery } from '@tanstack/react-query'
import { t } from '@/lib/i18n'
import { type Recipe, recipesQueryOptions } from './api'

/**
 * Why the planner never uses an ingredient (#384): no recipe has it, or only
 * these side recipes do and no main has any of them as a side, A–Ö.
 */
export type UnusedIngredient = {
  sides: Recipe[]
}

/** The side recipes no main has among its sides: they are never planned. */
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
 * Tells why an ingredient is never planned, or undefined when it can be: a
 * main has it in its lines or as a plain side, or has a side recipe with it.
 */
export function unusedIngredientFinder(
  recipes: Recipe[]
): (ingredientId: string) => UnusedIngredient | undefined {
  const unused = unusedSides(recipes)
  const planned = new Set(
    recipes
      .filter((recipe) => !unused.includes(recipe))
      .flatMap((recipe) => [
        ...recipe.lines.map((line) => line.ingredientId),
        ...recipe.sides.flatMap((side) =>
          side.kind === 'ingredient'
            ? [
                side.ingredientId
              ]
            : []
        )
      ])
  )
  return (ingredientId) =>
    planned.has(ingredientId)
      ? undefined
      : {
          sides: unused.filter((side) =>
            side.lines.some((line) => line.ingredientId === ingredientId)
          )
        }
}

/**
 * `unusedIngredientFinder` for the household's recipes. It finds nothing until
 * they are loaded, since the app doesn't know before that.
 */
export function useUnusedIngredient(): (
  ingredientId: string
) => UnusedIngredient | undefined {
  const { data } = useQuery({
    ...recipesQueryOptions(),
    select: unusedIngredientFinder
  })
  return data ?? (() => undefined)
}

/** The warning as a sentence. */
export function unusedIngredientText({ sides }: UnusedIngredient): string {
  return sides.length === 0
    ? t('recipes.unused.ingredient')
    : t('recipes.unused.ingredientInSides', {
        sides: sides.map((side) => side.name).join(', ')
      })
}
