import { isConflict, problemCode } from '@/api/problem'
import type {
  BaseUnit,
  FreezerMode,
  Ingredient,
  IngredientInput,
  StoreCategory
} from './api'

export const BASE_UNITS: {
  value: BaseUnit
  label: string
  short: string
}[] = [
  {
    value: 'g',
    label: 'Gram',
    short: 'g'
  },
  {
    value: 'ml',
    label: 'Milliliter',
    short: 'ml'
  },
  {
    value: 'pieces',
    label: 'Styck',
    short: 'st'
  }
]

export const FREEZER_MODES: {
  value: FreezerMode
  label: string
  description: string
}[] = [
  {
    value: 'wholePack',
    label: 'Hel förpackning',
    description: 'Tinas hel, t.ex. fläskfilé eller färs.'
  },
  {
    value: 'loose',
    label: 'Lösvikt',
    description: 'Tas ur påsen efter behov, t.ex. tortillabröd eller ärtor.'
  }
]

export function unitShort(unit: BaseUnit): string {
  return BASE_UNITS.find((u) => u.value === unit)?.short ?? unit
}

/** Freezer mode in full, e.g. in the mobile freezer chip. */
export function freezerLabel(mode: FreezerMode | null): string {
  return mode === 'loose' ? 'Lösvikt' : 'Hel förpackning'
}

/** Freezer mode, short enough to sit beside an icon in the row. */
export function freezerShort(mode: FreezerMode | null): string {
  return mode === 'loose' ? 'Lösvikt' : 'Hel förp.'
}

/**
 * When to thaw, without the verb: "1 dag innan", "Samma dag". Undefined
 * when it needs no thawing ahead.
 */
export function thawShort(days: number | null): string | undefined {
  if (days === null) return undefined
  if (days === 0) return 'Samma dag'
  return days === 1 ? '1 dag innan' : `${days} dagar innan`
}

/** When to thaw, as a phrase: "tina 1 dag innan", "tina samma dag". */
export function thawPhrase(days: number | null): string | undefined {
  const short = thawShort(days)
  return short ? `tina ${short.toLocaleLowerCase('sv')}` : undefined
}

const collator = new Intl.Collator('sv')

export const UNCATEGORISED = 'Utan kategori'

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
    category: UNCATEGORISED,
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
  return `Det finns redan en ingrediens som heter ${name.trim()}. Välj ett annat namn.`
}

/** What in the household uses an ingredient, as far as the lists show. */
export type IngredientUsage = {
  /** Recipes with a line of it. */
  recipes: number
  /** Its packs in the freezer. */
  packs: number
}

function countPhrase(count: number, one: string, many: string): string {
  return `${count} ${count === 1 ? one : many}`
}

function unitLabel(unit: BaseUnit): string {
  return (
    BASE_UNITS.find((u) => u.value === unit)?.label ?? unit
  ).toLocaleLowerCase('sv')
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
  const uses = [
    usage.recipes > 0 ? countPhrase(usage.recipes, 'recept', 'recept') : '',
    usage.packs > 0
      ? `${countPhrase(usage.packs, 'förpackning', 'förpackningar')} i frysen`
      : ''
  ].filter(Boolean)
  if (uses.length === 0) return undefined
  return `Grundenheten kan inte ändras medan ${uses.join(' och ')} använder ${ingredient.name}. Behåll ${unitLabel(ingredient.baseUnit)}, eller ta bort ${ingredient.name} ur dem först.`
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
  return `Det ligger ${countPhrase(packs, 'förpackning', 'förpackningar')} ${ingredient.name} i frysen. Ta ut ${packs === 1 ? 'den' : 'dem'} ur frysen innan du bockar ur Kan frysas.`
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
  if (!isConflict(error)) return 'Det gick inte att spara. Försök igen.'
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
    return `Det ligger förpackningar ${ingredient.name} i frysen. Ta ut dem ur frysen, eller bocka i Kan frysas igen.`
  }
  if (ingredient && code === 'unitInUse') {
    return `Grundenheten kan inte ändras eftersom recept eller förpackningar i frysen använder ${ingredient.name}. Behåll ${unitLabel(ingredient.baseUnit)}, eller ta bort ${ingredient.name} ur dem först.`
  }
  if (code === 'duplicateName') return duplicateIngredientMessage(input.name)
  return 'Det gick inte att spara. Försök igen.'
}

/** A 409 from removing an ingredient that a recipe or the freezer uses. */
export function ingredientInUseMessage(name: string): string {
  return `Det går inte att ta bort ${name} eftersom den används, till exempel i ett recept eller i frysen.`
}

/**
 * A duplicate store category name: a 409 from the API, when another member
 * added it after the list was loaded.
 */
export function duplicateCategoryMessage(name: string): string {
  return `Det finns redan en kategori som heter ${name.trim()}. Välj den i listan.`
}

/**
 * A store category can't be renamed to another category's name: from the
 * rename form's own check, or a 409 from the API.
 */
export function categoryNameTakenMessage(name: string): string {
  return `Det finns redan en kategori som heter ${name.trim()}. Välj ett annat namn.`
}

/**
 * A duplicate protein family name: a 409 from the API, when another member
 * added a family with that name after the list was loaded. A new family can
 * then be picked from the list; an edited one needs another name.
 */
export function duplicateFamilyMessage(name: string, editing: boolean): string {
  return `Det finns redan en familj som heter ${name.trim()}. ${
    editing ? 'Välj ett annat namn.' : 'Välj den i listan.'
  }`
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
