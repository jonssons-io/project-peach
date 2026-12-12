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

/**
 * Whether a 409 from saving this ingredient can only mean a duplicate name.
 * Creating one, yes. An edit is also refused (409) when it changes the base
 * unit while recipes or freezer packs use it, or stops it being freezable
 * while it has packs, and the API doesn't say which (TODO(#143): read its
 * problem code instead). So only an edit that does neither is a duplicate.
 */
export function isDuplicateNameConflict(
  ingredient: Ingredient | undefined,
  input: IngredientInput
): boolean {
  return (
    !ingredient || (input.baseUnit === ingredient.baseUnit && input.canBeFrozen)
  )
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
