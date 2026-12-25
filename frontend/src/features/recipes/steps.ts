import { t } from '@/lib/i18n'

/** The recipe form's steps, in order (#356). */
export const RECIPE_STEPS = [
  'dish',
  'ingredients',
  'sides',
  'planning',
  'review'
] as const

export type RecipeStep = (typeof RECIPE_STEPS)[number]

/** The step a form field is on, from its name, e.g. `lines[2].amount`. */
export function stepOfField(name: string): RecipeStep {
  switch (name.split(/[.[]/)[0]) {
    case 'lines':
    case 'mainProteinIngredientId':
      return 'ingredients'
    case 'sides':
      return 'sides'
    case 'favourite':
    case 'leftoverFriendly':
    case 'freezable':
    case 'specialTags':
      return 'planning'
    case 'instructions':
    case 'sourceUrl':
      return 'review'
    default:
      return 'dish'
  }
}

/** What a field is called when the form lists what stops a save. */
function problemLabel(
  name: string,
  /** The ingredient or recipe on a line or side, if one is picked. */
  itemName: (field: 'lines' | 'sides', index: number) => string | undefined
): string {
  const item = /^(lines|sides)\[(\d+)\]\.(\w+)$/.exec(name)
  if (item) {
    const picked = itemName(item[1] as 'lines' | 'sides', Number(item[2]))
    if (item[3] === 'ingredientId')
      return t('recipes.form.line.ingredientLabel')
    return picked
      ? t('recipes.form.problems.amountOf', {
          name: picked
        })
      : t('recipes.form.line.amountLabel')
  }
  switch (name) {
    case 'name':
      return t('recipes.form.name.label')
    case 'servings':
      return t('recipes.form.servings.label')
    case 'cookingMinutes':
      return t('recipes.form.cookingMinutes.label')
    case 'lines':
      return t('recipes.form.lines.legend')
    case 'mainProteinIngredientId':
      return t('recipes.form.mainProtein.label')
    case 'emoji':
      return t('recipes.emojiField.legend')
    case 'instructions':
      return t('recipes.form.instructions.label')
    case 'sourceUrl':
      return t('recipes.form.sourceUrl.label')
    default:
      return t('recipes.form.problems.other')
  }
}

/** What stops the recipe being saved on one step, by name. */
export type StepProblems = {
  step: RecipeStep
  labels: string[]
}

/**
 * The fields with an error, gathered by step in the steps' order. The same
 * label is listed once, e.g. when several rows have no ingredient.
 */
export function stepProblems(
  fieldNames: string[],
  steps: readonly RecipeStep[],
  itemName: Parameters<typeof problemLabel>[1]
): StepProblems[] {
  return steps.flatMap((step) => {
    const names = fieldNames.filter((name) => stepOfField(name) === step)
    if (names.length === 0) return []
    return [
      {
        step,
        labels: [
          ...new Set(names.map((name) => problemLabel(name, itemName)))
        ]
      }
    ]
  })
}
