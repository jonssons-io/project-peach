import { offlineSaveMessage } from '@/api/offline'
import { isConflict, problemCode } from '@/api/problem'
import { t } from '@/lib/i18n'
import type {
  BaseUnit,
  FreezerMode,
  Ingredient,
  IngredientInput,
  StoreCategory,
  UnusedIngredient
} from './api'

const UNITS: BaseUnit[] = [
  'g',
  'ml',
  'pieces'
]

/** The base units with their names: "Gram" and the short "g". */
export function baseUnits(): {
  value: BaseUnit
  label: string
  short: string
}[] {
  return UNITS.map((value) => ({
    value,
    label: t(`ingredients.units.${value}.label`),
    short: t(`ingredients.units.${value}.short`)
  }))
}

const MODES: FreezerMode[] = [
  'wholePack',
  'loose'
]

export function freezerModes(): {
  value: FreezerMode
  label: string
  description: string
}[] {
  return MODES.map((value) => ({
    value,
    label: t(`ingredients.freezerModes.${value}.label`),
    description: t(`ingredients.freezerModes.${value}.description`)
  }))
}

export function unitShort(unit: BaseUnit): string {
  return t(`ingredients.units.${unit}.short`)
}

/** Freezer mode in full, e.g. in the mobile freezer chip. */
export function freezerLabel(mode: FreezerMode | null): string {
  return t(
    `ingredients.freezerModes.${mode === 'loose' ? 'loose' : 'wholePack'}.label`
  )
}

/** Freezer mode, short enough to sit beside an icon in the row. */
export function freezerShort(mode: FreezerMode | null): string {
  return t(
    `ingredients.freezerModes.${mode === 'loose' ? 'loose' : 'wholePack'}.short`
  )
}

/** "Kan frysas: hel förpackning", the freezer icon's tooltip in the row. */
export function frozenTitle(mode: FreezerMode | null): string {
  return t(
    `ingredients.details.frozenTitle.${mode === 'loose' ? 'loose' : 'wholePack'}`
  )
}

function thawText(
  form: 'short' | 'phrase' | 'title',
  days: number | null
): string | undefined {
  if (days === null) return undefined
  if (days === 0) return t(`ingredients.thaw.${form}.sameDay`)
  return t(`ingredients.thaw.${form}.daysBefore`, {
    count: days
  })
}

/**
 * When to thaw, without the verb: "1 dag innan", "Samma dag". Undefined
 * when it needs no thawing ahead.
 */
export function thawShort(days: number | null): string | undefined {
  return thawText('short', days)
}

/** When to thaw, as a phrase: "tina 1 dag innan", "tina samma dag". */
export function thawPhrase(days: number | null): string | undefined {
  return thawText('phrase', days)
}

/** When to thaw, as a tooltip: "Tina 1 dag innan", "Tina samma dag". */
export function thawTitle(days: number | null): string | undefined {
  return thawText('title', days)
}

const collator = new Intl.Collator('sv')

/** The heading for ingredients whose store category is missing. */
export const uncategorised = () => t('ingredients.uncategorised')

export type IngredientGroup = {
  /** The store category's id, or null for ingredients without one. */
  categoryId: string | null
  category: string
  ingredients: Ingredient[]
}

/**
 * Groups ingredients under their store category, both sorted A–Ö, with
 * ingredients whose category is missing last. Without a search every
 * category is included, even empty ones, so ingredients can be dragged into
 * them. With a search (anywhere in the name, ignoring case) only categories
 * with matches are.
 */
export function groupIngredients(
  ingredients: Ingredient[],
  categories: StoreCategory[],
  search = ''
): IngredientGroup[] {
  const query = search.trim().toLocaleLowerCase('sv')
  const known = new Set(categories.map((c) => c.id))
  const matches = ingredients
    .filter(
      (ingredient) =>
        !query || ingredient.name.toLocaleLowerCase('sv').includes(query)
    )
    .sort((a, b) => collator.compare(a.name, b.name))

  const groups: IngredientGroup[] = sortCategories(categories).map(
    (category) => ({
      categoryId: category.id,
      category: category.name,
      ingredients: matches.filter((i) => i.storeCategoryId === category.id)
    })
  )
  groups.push({
    categoryId: null,
    category: uncategorised(),
    ingredients: matches.filter((i) => !known.has(i.storeCategoryId))
  })

  return groups.filter(
    (group) =>
      group.ingredients.length > 0 || (!query && group.categoryId !== null)
  )
}

export function sortCategories(categories: StoreCategory[]): StoreCategory[] {
  return [
    ...categories
  ].sort((a, b) => collator.compare(a.name, b.name))
}

/**
 * A duplicate ingredient name, from the form's own check or a 409 from the
 * API (another member added it meanwhile).
 */
export function duplicateIngredientMessage(name: string): string {
  return t('ingredients.errors.duplicateIngredient', {
    name: name.trim()
  })
}

/** What in the household uses an ingredient, as far as the lists show. */
export type IngredientUsage = {
  /** Recipes with a line of it. */
  recipes: number
  /** Its packs in the freezer. */
  packs: number
}

function unitInSentence(unit: BaseUnit): string {
  return t(`ingredients.units.${unit}.inSentence`)
}

/**
 * The base unit can't change while recipe lines or freezer packs use the
 * ingredient: their amounts are in the old unit. Shown before saving, when
 * the lists say so. Undefined when nothing uses it.
 */
export function unitLockedMessage(
  ingredient: Ingredient,
  usage: IngredientUsage
): string | undefined {
  const recipes =
    usage.recipes > 0
      ? t('ingredients.unitLocked.recipes', {
          count: usage.recipes
        })
      : undefined
  const packs =
    usage.packs > 0
      ? t('ingredients.unitLocked.packs', {
          count: usage.packs
        })
      : undefined
  const uses =
    recipes && packs
      ? t('ingredients.unitLocked.both', {
          recipes,
          packs
        })
      : (recipes ?? packs)
  if (!uses) return undefined
  return t('ingredients.unitLocked.message', {
    uses,
    name: ingredient.name,
    unit: unitInSentence(ingredient.baseUnit)
  })
}

/**
 * An ingredient with packs in the freezer must stay freezable. Shown before
 * saving, when the freezer list says so. Undefined when it has no packs.
 */
export function frozenLockedMessage(
  ingredient: Ingredient,
  packs: number
): string | undefined {
  if (packs === 0) return undefined
  return t('ingredients.frozenLocked', {
    count: packs,
    name: ingredient.name
  })
}

/**
 * Why saving an ingredient failed, for the form. A 409 has three causes,
 * told apart by the Problem JSON's code (#143). Without a code (an older
 * backend) the cause is worked out from the request, in the order the
 * backend checks: stopping it being freezable, then changing its base unit,
 * then the name.
 */
export function ingredientSaveErrorMessage(
  error: unknown,
  ingredient: Ingredient | undefined,
  input: IngredientInput
): string {
  // A 422 the form can't cause itself: it sends one choice. An older tab or
  // another client could.
  if (problemCode(error) === 'freshAndFreezable') {
    return t('ingredients.errors.freshAndFreezable')
  }
  if (!isConflict(error)) {
    return offlineSaveMessage(error) ?? t('ingredients.errors.saveFailed')
  }
  const code =
    problemCode(error) ??
    (!ingredient
      ? 'duplicateName'
      : ingredient.canBeFrozen && !input.canBeFrozen
        ? 'frozenInUse'
        : ingredient.baseUnit !== input.baseUnit
          ? 'unitInUse'
          : 'duplicateName')
  if (ingredient && code === 'frozenInUse') {
    return t('ingredients.errors.frozenInUse', {
      name: ingredient.name
    })
  }
  if (ingredient && code === 'unitInUse') {
    return t('ingredients.errors.unitInUse', {
      name: ingredient.name,
      unit: unitInSentence(ingredient.baseUnit)
    })
  }
  if (code === 'duplicateName') return duplicateIngredientMessage(input.name)
  return t('ingredients.errors.saveFailed')
}

/** A 409 from removing an ingredient that a recipe or the freezer uses. */
export function ingredientInUseMessage(name: string): string {
  return t('ingredients.errors.ingredientInUse', {
    name
  })
}

/**
 * A duplicate store category name: a 409 from the API, when another member
 * added it after the list was loaded.
 */
export function duplicateCategoryMessage(name: string): string {
  return t('ingredients.errors.duplicateCategory', {
    name: name.trim()
  })
}

/**
 * A store category can't be renamed to another category's name: from the
 * rename form's own check, or a 409 from the API.
 */
export function categoryNameTakenMessage(name: string): string {
  return t('ingredients.errors.categoryNameTaken', {
    name: name.trim()
  })
}

/**
 * A duplicate protein family name: a 409 from the API, when another member
 * added a family with that name after the list was loaded. A new family can
 * then be picked from the list; an edited one needs another name.
 */
export function duplicateFamilyMessage(name: string, editing: boolean): string {
  return t(
    editing
      ? 'ingredients.errors.duplicateFamilyEdit'
      : 'ingredients.errors.duplicateFamilyNew',
    {
      name: name.trim()
    }
  )
}

/** Case-insensitive name match, the way the household thinks of duplicates. */
export function sameName(a: string, b: string): boolean {
  return (
    collator.compare(
      a.trim().toLocaleLowerCase('sv'),
      b.trim().toLocaleLowerCase('sv')
    ) === 0
  )
}

/** The warning on an ingredient the planner never uses, as a sentence (#384). */
export function unusedIngredientText({ sides }: UnusedIngredient): string {
  return sides.length === 0
    ? t('recipes.unused.ingredient')
    : t('recipes.unused.ingredientInSides', {
        sides: sides.map((side) => side.name).join(', ')
      })
}
