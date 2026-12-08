import type { Ingredient, ProteinFamily } from '@/features/ingredients/api'
import type { Recipe } from './api'

/** The emoji of a recipe with no override and no protein. */
export const PLATE_EMOJI = '🍽️'

/**
 * The protein ingredients among a recipe's lines, in line order, each once.
 * Lines whose ingredient is unknown or not a protein are skipped.
 */
export function proteinIngredients(
  ingredientIds: string[],
  ingredients: Ingredient[]
): Ingredient[] {
  const found: Ingredient[] = []
  for (const id of ingredientIds) {
    const ingredient = ingredients.find((i) => i.id === id)
    if (ingredient?.isProtein && !found.includes(ingredient)) {
      found.push(ingredient)
    }
  }
  return found
}

/**
 * The main protein picked from `proteins`: the only one, or the one with
 * `mainId` when there are several. Undefined when there's none, or when
 * there are several and `mainId` isn't one of them.
 */
export function pickMainProtein(
  proteins: Ingredient[],
  mainId: string | null | undefined
): Ingredient | undefined {
  if (proteins.length === 1) return proteins[0]
  return proteins.find((p) => p.id === mainId)
}

/** A recipe's main protein ingredient and its family, worked out. */
export type RecipeProtein = {
  ingredient: Ingredient
  family: ProteinFamily | undefined
}

export function recipeProtein(
  recipe: Recipe,
  ingredients: Ingredient[],
  families: ProteinFamily[]
): RecipeProtein | undefined {
  const ingredient = pickMainProtein(
    proteinIngredients(
      recipe.lines.map((line) => line.ingredientId),
      ingredients
    ),
    recipe.mainProteinIngredientId
  )
  if (!ingredient) return undefined
  return {
    ingredient,
    family: families.find((f) => f.id === ingredient.proteinFamilyId)
  }
}

/**
 * The emoji that stands for a recipe: its own override, else its main
 * protein family's, else a plate.
 */
export function recipeEmoji(
  emoji: string | null,
  protein: RecipeProtein | undefined
): string {
  return emoji ?? protein?.family?.emoji ?? PLATE_EMOJI
}

const collator = new Intl.Collator('sv')

/**
 * Every special tag used on any recipe, each once (case ignored, the first
 * spelling kept), A–Ö.
 */
export function allSpecialTags(recipes: Recipe[]): string[] {
  const tags: string[] = []
  for (const recipe of recipes) {
    for (const tag of recipe.specialTags) {
      if (!tags.some((t) => sameTag(t, tag))) tags.push(tag)
    }
  }
  return tags.sort((a, b) => collator.compare(a, b))
}

export function sameTag(a: string, b: string): boolean {
  return a.trim().toLocaleLowerCase('sv') === b.trim().toLocaleLowerCase('sv')
}
