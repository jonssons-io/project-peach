import { isConflict, problemCode } from '@/api/problem'

const SAVE_FAILED = 'Det gick inte att spara. Försök igen.'

/**
 * A duplicate recipe name, from the form's own check or a 409 from the API
 * (another member added it meanwhile).
 */
export function duplicateRecipeMessage(name: string): string {
  return `Det finns redan ett recept som heter ${name.trim()}. Välj ett annat namn.`
}

/**
 * Why saving a recipe failed. A 409 on create or update is a duplicate
 * name, the only conflict the contract has for them; its `code` (#143)
 * says so too.
 */
export function recipeSaveErrorMessage(error: unknown, name: string): string {
  if (!isConflict(error)) return SAVE_FAILED
  const code = problemCode(error)
  return code === undefined || code === 'duplicateName'
    ? duplicateRecipeMessage(name)
    : SAVE_FAILED
}

/**
 * Why removing a recipe failed. A 409 (`inUse`) means ready-made meals of
 * it are in the freezer (#157): planned dinners never block it.
 */
export function recipeDeleteErrorMessage(error: unknown, name: string): string {
  if (isConflict(error) && (problemCode(error) ?? 'inUse') === 'inUse') {
    return `Det går inte att ta bort ${name} eftersom det finns färdiga portioner av receptet i frysen. Ta ut dem ur frysen först.`
  }
  return 'Det gick inte att ta bort receptet. Försök igen.'
}
