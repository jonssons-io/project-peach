import { offlineRemoveMessage, offlineSaveMessage } from '@/api/offline'
import { isConflict, problemCode } from '@/api/problem'
import { t } from '@/lib/i18n'

/** "30 min", or that a recipe with 0 minutes isn't cooked (#342). */
export function cookingTime(minutes: number): string {
  return minutes === 0
    ? t('recipes.noCooking')
    : t('recipes.minutesShort', {
        minutes
      })
}

const saveFailed = () => t('recipes.errors.saveFailed')

/**
 * A duplicate recipe name, from the form's own check or a 409 from the API
 * (another member added it meanwhile).
 */
export function duplicateRecipeMessage(name: string): string {
  return t('recipes.errors.duplicateName', {
    name: name.trim()
  })
}

/**
 * Why saving a recipe failed. A 409 on create or update is a duplicate
 * name, the only conflict the contract has for them; its `code` (#143)
 * says so too.
 */
export function recipeSaveErrorMessage(error: unknown, name: string): string {
  if (!isConflict(error)) return offlineSaveMessage(error) ?? saveFailed()
  const code = problemCode(error)
  return code === undefined || code === 'duplicateName'
    ? duplicateRecipeMessage(name)
    : saveFailed()
}

/**
 * Why removing a recipe failed. A 409 (`inUse`) means ready-made meals of
 * it are in the freezer (#157): planned dinners never block it.
 */
export function recipeDeleteErrorMessage(error: unknown, name: string): string {
  if (isConflict(error) && (problemCode(error) ?? 'inUse') === 'inUse') {
    return t('recipes.errors.deleteInUse', {
      name
    })
  }
  return offlineRemoveMessage(error) ?? t('recipes.errors.deleteFailed')
}
