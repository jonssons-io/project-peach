import type { Ingredient } from '@/features/ingredients/api'
import { unitShort } from '@/features/ingredients/labels'
import type { Recipe } from '@/features/recipes/api'
import { t } from '@/lib/i18n'
import type { FreezerPack, FreezerPackGroup } from './api'
import type { FreezerMeal, FreezerMealGroup } from './meals-api'

/** A local date as YYYY-MM-DD, the format the API uses. */
export function toIsoDate(date: Date): string {
  const y = date.getFullYear()
  const m = String(date.getMonth() + 1).padStart(2, '0')
  const d = String(date.getDate()).padStart(2, '0')
  return `${y}-${m}-${d}`
}

export function todayIso(today = new Date()): string {
  return toIsoDate(today)
}

/** The date `days` days before `today`, as YYYY-MM-DD. */
export function daysAgoIso(days: number, today = new Date()): string {
  return toIsoDate(
    new Date(today.getFullYear(), today.getMonth(), today.getDate() - days)
  )
}

const numberFormat = new Intl.NumberFormat('sv')

/** An amount with the ingredient's unit: "1 500 g", "8 st". */
export function formatSize(size: number, ingredient?: Ingredient): string {
  const unit = ingredient ? unitShort(ingredient.baseUnit) : ''
  return `${numberFormat.format(size)} ${unit}`.trim()
}

export type SizeChip = {
  /** What is left of each pack in the chip. */
  size: number
  /** What the active plan holds of each of them; 0 when it holds none (#20). */
  heldAmount: number
  /** The packs of this size, oldest first. */
  packs: FreezerPack[]
}

/**
 * Packs of the same size (and the same hold) merged into one chip ("3 × 900 g"), largest
 * first. Each chip keeps its packs oldest first.
 */
export function sizeChips(packs: FreezerPack[]): SizeChip[] {
  // A pack the plan holds part of is not the same as one it doesn't.
  const bySize = new Map<string, FreezerPack[]>()
  for (const pack of packs) {
    const key = `${pack.size}:${pack.heldAmount}`
    bySize.set(key, [
      ...(bySize.get(key) ?? []),
      pack
    ])
  }
  return [
    ...bySize.values()
  ]
    .map((list) => ({
      size: list[0].size,
      heldAmount: list[0].heldAmount,
      packs: list.sort((x, y) => x.addedOn.localeCompare(y.addedOn))
    }))
    .sort((x, y) => y.size - x.size || x.heldAmount - y.heldAmount)
}

/** "900 g", or "3 × 900 g" for several packs of the same size. */
export function chipLabel(chip: SizeChip, ingredient?: Ingredient): string {
  const size = formatSize(chip.size, ingredient)
  return chip.packs.length > 1 ? `${chip.packs.length} × ${size}` : size
}

/** Loose ingredients go in their own section; everything else is whole packs. */
export function isLoose(group: StashGroup): boolean {
  return group.ingredient?.freezerMode === 'loose'
}

/** The name shown for an ingredient that is gone from the list. */
export const unknownIngredient = () => t('freezer.unknownIngredient')

export type StashGroup = {
  ingredientId: string
  /** Undefined if the ingredient is gone from the list. */
  ingredient?: Ingredient
  name: string
  packs: FreezerPack[]
  total: number
  /** Why the planner never uses the ingredient, or null when it does (#384). */
  unused: FreezerPackGroup['unused']
}

const collator = new Intl.Collator('sv')

/**
 * Joins the stash with the ingredient list: one group per ingredient with
 * packs, sorted A–Ö, each group's packs oldest first.
 */
export function groupStash(
  stash: FreezerPackGroup[],
  ingredients: Ingredient[]
): StashGroup[] {
  return stash
    .filter((group) => group.packs.length > 0)
    .map((group) => {
      const ingredient = ingredients.find((i) => i.id === group.ingredientId)
      return {
        ingredientId: group.ingredientId,
        ingredient,
        name: ingredient?.name ?? unknownIngredient(),
        packs: [
          ...group.packs
        ].sort((a, b) => a.addedOn.localeCompare(b.addedOn)),
        total: group.packs.reduce((sum, pack) => sum + pack.size, 0),
        unused: group.unused
      }
    })
    .sort((a, b) => collator.compare(a.name, b.name))
}

/** The ingredients that can go in the freezer, A–Ö. */
export function freezableIngredients(ingredients: Ingredient[]): Ingredient[] {
  return ingredients
    .filter((i) => i.canBeFrozen)
    .sort((a, b) => collator.compare(a.name, b.name))
}

// Ready-made meals (#57)

/** "1 portion", "4 portioner". */
export function formatServings(servings: number): string {
  return t('freezer.servings', {
    count: servings
  })
}

/** The name shown for a recipe that is gone from the list. */
export const unknownRecipe = () => t('freezer.unknownRecipe')

export type MealGroup = {
  recipeId: string
  /** Undefined if the recipe is gone from the list. */
  recipe?: Recipe
  name: string
  meals: FreezerMeal[]
  /** Servings of every meal together. */
  total: number
}

/**
 * Joins the meals with the recipe list: one group per recipe with meals,
 * sorted A–Ö, each group's meals oldest first.
 */
export function groupMeals(
  groups: FreezerMealGroup[],
  recipes: Recipe[]
): MealGroup[] {
  return groups
    .filter((group) => group.meals.length > 0)
    .map((group) => {
      const recipe = recipes.find((r) => r.id === group.recipeId)
      return {
        recipeId: group.recipeId,
        recipe,
        name: recipe?.name ?? unknownRecipe(),
        meals: [
          ...group.meals
        ].sort((a, b) => a.addedOn.localeCompare(b.addedOn)),
        total: group.meals.reduce((sum, meal) => sum + meal.servings, 0)
      }
    })
    .sort((a, b) => collator.compare(a.name, b.name))
}

/** The recipes tagged freezable, A–Ö. */
export function freezableRecipes(recipes: Recipe[]): Recipe[] {
  return recipes
    .filter((r) => r.freezable)
    .sort((a, b) => collator.compare(a.name, b.name))
}
