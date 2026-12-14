// The logic of a recipe import's review (#249): turning a draft into form
// values, working out amounts from what the line parser measured, and
// merging lines before saving. No React in here.
import { problemCode, problemStatus } from '@/api/problem'
import type { BaseUnit, Ingredient } from '@/features/ingredients/api'
import type { BaseUnitAmount, IngredientLineDraft, RecipeDraft } from './api'
import { amountText, roundAmount } from './scale'

/** How long the client waits for the import. The backend gives up at ~15 s. */
export const IMPORT_TIMEOUT_MS = 30_000

/** The most lines a recipe holds (`RecipeInput`). */
export const MAX_RECIPE_LINES = 100

/** What the paste box takes: the contract's limits on `IngredientLinesInput`. */
export const PASTE_LIMITS = {
  lines: 100,
  characters: 20_000
} as const

/** What a review line remembers about where it came from. */
export type LineSource = {
  /** The line as the page or the user wrote it, kept visible. */
  text: string
  /** A heading row: removable, and never saved. */
  heading: boolean
  /** The parser's name for the ingredient, to prefill a quick-add. */
  name: string | null
  /**
   * The amount in grams, millilitres or pieces for `basis` servings (or as it
   * is when `basis` is null). Amounts are worked out from it.
   */
  measured: BaseUnitAmount | null
  /** The servings `measured` is for; null when nothing can scale it. */
  basis: number | null
}

/** A draft with nothing read: the manual form with the link kept. */
export function emptyDraft(sourceUrl: string): RecipeDraft {
  return {
    name: null,
    servings: null,
    pageServings: null,
    cookingMinutes: null,
    instructions: null,
    sourceUrl,
    lines: []
  }
}

export function lineSource(
  line: IngredientLineDraft,
  basis: number | null
): LineSource {
  return {
    text: line.text,
    heading: line.heading,
    name: line.name,
    measured: line.measured,
    basis
  }
}

/** The amount as the form shows it, from what the server worked out. */
export function draftAmountText(line: IngredientLineDraft): string {
  return line.heading || line.amount == null ? '' : amountText(line.amount)
}

/** Servings typed in the form, if they're a number a recipe can hold. */
export function servingsNumber(
  text: string,
  {
    min,
    max
  }: {
    min: number
    max: number
  }
): number | undefined {
  const number = Number(text.trim())
  return text.trim() !== '' &&
    Number.isInteger(number) &&
    number >= min &&
    number <= max
    ? number
    : undefined
}

/** How much a line's amounts grow when the recipe is for `servings`. */
export function scaleFactor(
  basis: number | null,
  servings: number | undefined
): number {
  return basis !== null && servings !== undefined ? servings / basis : 1
}

/**
 * `measured` for `factor` times the servings, in the ingredient's base unit
 * as form text. Empty when it can't be: no ingredient, nothing measured, or a
 * different kind of unit (grams are never turned into millilitres).
 */
export function amountFromMeasured(
  measured: BaseUnitAmount | null,
  ingredient: Pick<Ingredient, 'baseUnit'> | undefined,
  factor: number
): string {
  if (!measured || !ingredient || measured.unit !== ingredient.baseUnit) {
    return ''
  }
  return amountText(roundAmount(measured.amount * factor, measured.unit))
}

/**
 * What `measured` becomes when the user types an amount: the same amount for
 * the line's basis servings, so it still scales when the servings change.
 */
export function measuredFromTyped(
  amount: number,
  unit: BaseUnit,
  factor: number
): BaseUnitAmount {
  return {
    amount: amount / factor,
    unit
  }
}

/** One line of a recipe to save, before lines are merged. */
type Amounted = {
  ingredientId: string
  amount: number
}

/**
 * Lines of the same ingredient become one, summed, in the order of the first.
 * The same ingredient always has the same base unit, so the kinds match.
 */
export function mergeLines<T extends Amounted>(lines: T[]): T[] {
  const merged: T[] = []
  for (const line of lines) {
    const same = merged.find(
      (other) => line.ingredientId && other.ingredientId === line.ingredientId
    )
    if (same) {
      // Three decimals, so 0.1 + 0.2 is 0.3.
      same.amount = Math.round((same.amount + line.amount) * 1000) / 1000
    } else {
      merged.push({
        ...line
      })
    }
  }
  return merged
}

/** Why an import failed, for the text shown. */
export type ImportError =
  /** The client gave up waiting (about 30 s). */
  | 'timeout'
  /** `linkNotAllowed`: not a public http or https link. */
  | 'linkNotAllowed'
  /** `pageNotReadable` or `noRecipeOnPage`: "Couldn't read this page". */
  | 'unreadable'
  /** Anything else: no answer, a 422 without a code, an unreleased backend. */
  | 'other'

export function importErrorKind(error: unknown): ImportError {
  if (error instanceof DOMException && error.name === 'AbortError') {
    return 'timeout'
  }
  if (problemStatus(error) === 422) {
    const code = problemCode(error)
    if (code === 'linkNotAllowed') return 'linkNotAllowed'
    if (code === 'pageNotReadable' || code === 'noRecipeOnPage') {
      return 'unreadable'
    }
  }
  return 'other'
}
