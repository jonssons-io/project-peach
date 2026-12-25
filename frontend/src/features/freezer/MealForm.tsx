import { useForm } from '@tanstack/react-form'
import { Link } from '@tanstack/react-router'
import { useTranslation } from 'react-i18next'
import { NumberField } from '@/components/form/NumberField'
import { SelectField } from '@/components/form/SelectField'
import { Button } from '@/components/ui/button'
import type { Recipe } from '@/features/recipes/api'
import { t as translate } from '@/lib/i18n'
import { freezableRecipes } from './labels'
import type { FreezerMeal, FreezerMealInput } from './meals-api'

export const MAX_MEAL_SERVINGS = 50
export const MAX_MEAL_COUNT = 20

type FormValues = {
  recipeId: string
  /** Kept as text while editing. */
  servings: string
  count: string
}

function toFormValues(
  meal: FreezerMeal | undefined,
  recipeId: string,
  recipes: Recipe[]
): FormValues {
  if (meal) {
    return {
      recipeId: meal.recipeId,
      servings: meal.servings.toString(),
      count: '1'
    }
  }
  const recipe = recipes.find((r) => r.id === recipeId)
  return {
    recipeId,
    servings: recipe?.servings.toString() ?? '',
    count: '1'
  }
}

export type MealFormValues = {
  input: FreezerMealInput
  /** How many identical meals to add. Always 1 when editing. */
  count: number
}

export function toInput(values: FormValues): MealFormValues {
  return {
    input: {
      recipeId: values.recipeId,
      servings: Number(values.servings.trim())
    },
    count: Number(values.count.trim())
  }
}

function wholeNumberError(value: string, min: number, max: number) {
  const n = Number(value.trim())
  if (value.trim() === '' || !Number.isInteger(n) || n < min || n > max) {
    return translate('freezer.form.wholeNumber', {
      min,
      max: max.toLocaleString('sv')
    })
  }
  return undefined
}

export type MealFormProps = {
  /** The meal to edit. Leave out to add new meals. */
  meal?: FreezerMeal
  /** Preselects the recipe of new meals. */
  initialRecipeId?: string
  /** Every recipe; only the freezable ones are offered. */
  recipes: Recipe[]
  onSubmit: (values: MealFormValues) => Promise<void>
  onCancel: () => void
  saveFailed?: boolean
  /** The save failed because there was no signal (#354). */
  offline?: boolean
  /** The save was refused because the meal is a planned box (409). */
  plannedBox?: boolean
}

/**
 * A ready-made meal's fields, laid out for a DrawerShell: the fields scroll
 * and the buttons stay at the bottom. Adding can put several identical
 * meals in at once, e.g. a batch split into boxes.
 */
export function MealForm({
  meal,
  initialRecipeId = '',
  recipes,
  onSubmit,
  onCancel,
  saveFailed = false,
  offline = false,
  plannedBox = false
}: MealFormProps) {
  const { t } = useTranslation()
  const freezable = freezableRecipes(recipes)
  // An edited meal keeps its recipe listed, even if it's no longer tagged
  // freezable.
  const current = meal ? recipes.find((r) => r.id === meal.recipeId) : undefined
  const options = [
    ...freezable,
    ...(current && !current.freezable
      ? [
          current
        ]
      : [])
  ]
  const form = useForm({
    defaultValues: toFormValues(meal, initialRecipeId, recipes),
    onSubmit: ({ value }) => onSubmit(toInput(value))
  })

  if (options.length === 0) {
    return (
      <div className="grid justify-items-start gap-3 p-4 text-sm">
        <p>{t('freezer.mealForm.noneFreezable')}</p>
        <p className="text-muted-foreground">
          {t('freezer.mealForm.noneFreezableHint')}
        </p>
        <Link
          to="/recipes"
          className="font-medium underline underline-offset-4"
        >
          {t('freezer.mealForm.toRecipes')}
        </Link>
      </div>
    )
  }

  return (
    <form
      noValidate
      className="flex min-h-0 flex-1 flex-col"
      onSubmit={(event) => {
        event.preventDefault()
        void form.handleSubmit()
      }}
    >
      <div className="grid flex-1 content-start gap-6 overflow-y-auto p-4">
        <form.Field
          name="recipeId"
          validators={{
            onChange: ({ value }) =>
              value ? undefined : t('freezer.mealForm.recipeRequired')
          }}
          listeners={{
            onChange: ({ value }) => {
              // Until servings are typed by hand, follow the recipe's own.
              if (form.getFieldMeta('servings')?.isDirty) return
              const recipe = recipes.find((r) => r.id === value)
              form.setFieldValue(
                'servings',
                recipe?.servings.toString() ?? '',
                {
                  dontUpdateMeta: true
                }
              )
            }
          }}
        >
          {(field) => (
            <SelectField
              field={field}
              label={t('freezer.mealForm.recipeLabel')}
              required
              assistiveText={t('freezer.mealForm.recipeHint')}
              options={[
                {
                  value: '',
                  label: t('freezer.mealForm.recipePlaceholder')
                },
                ...options.map((r) => ({
                  value: r.id,
                  label: r.name
                }))
              ]}
            />
          )}
        </form.Field>

        <form.Field
          name="servings"
          validators={{
            onChange: ({ value }) =>
              wholeNumberError(value, 1, MAX_MEAL_SERVINGS)
          }}
        >
          {(field) => (
            <NumberField
              field={field}
              label={t('freezer.mealForm.servingsLabel')}
              required
              unit={t('freezer.servingsShort')}
              placeholder={t('freezer.mealForm.servingsPlaceholder')}
              assistiveText={
                meal
                  ? t('freezer.mealForm.servingsHintEdit')
                  : t('freezer.mealForm.servingsHintAdd')
              }
              className="max-w-48"
            />
          )}
        </form.Field>

        {meal ? null : (
          <form.Field
            name="count"
            validators={{
              onChange: ({ value }) =>
                wholeNumberError(value, 1, MAX_MEAL_COUNT)
            }}
          >
            {(field) => (
              <NumberField
                field={field}
                label={t('freezer.mealForm.countLabel')}
                required
                unit={t('freezer.form.countUnit')}
                assistiveText={t('freezer.mealForm.countHint')}
                className="max-w-48"
              />
            )}
          </form.Field>
        )}
      </div>

      <div className="grid shrink-0 gap-3 border-t p-4">
        {saveFailed ? (
          <p
            role="alert"
            className="text-destructive text-sm"
          >
            {plannedBox
              ? t('freezer.form.savePlannedBox')
              : offline
                ? t('offline.notSaved')
                : t('freezer.form.saveFailed')}
          </p>
        ) : null}
        <form.Subscribe
          selector={(state) => [
            state.canSubmit,
            state.isSubmitting
          ]}
        >
          {([canSubmit, isSubmitting]) => (
            <div className="flex justify-end gap-2">
              <Button
                variant="outline"
                onClick={onCancel}
              >
                {t('common.cancel')}
              </Button>
              <Button
                type="submit"
                disabled={!canSubmit || isSubmitting}
              >
                {isSubmitting ? t('common.saving') : t('common.save')}
              </Button>
            </div>
          )}
        </form.Subscribe>
      </div>
    </form>
  )
}
