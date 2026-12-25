import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { isNetworkFailure, problemCode } from '@/api/problem'
import { DrawerShell } from '@/components/drawer/DrawerShell'
import { Button } from '@/components/ui/button'
import { recipesQueryOptions } from '@/features/recipes/api'
import { MealForm } from './MealForm'
import { type FreezerMeal, useSaveFreezerMeal } from './meals-api'

type MealDrawerProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** The meal to edit. Leave out to add new meals. */
  meal?: FreezerMeal
  /** Preselects the recipe of new meals. */
  recipeId?: string
}

/** Puts ready-made meals in the freezer, or edits one, in a drawer. */
export function MealDrawer({
  open,
  onOpenChange,
  meal,
  recipeId
}: MealDrawerProps) {
  const { t } = useTranslation()
  return (
    <DrawerShell
      open={open}
      onOpenChange={onOpenChange}
      title={
        meal
          ? t('freezer.mealDrawer.titleEdit')
          : t('freezer.mealDrawer.titleAdd')
      }
      description={
        meal
          ? t('freezer.mealDrawer.descriptionEdit')
          : t('freezer.mealDrawer.descriptionAdd')
      }
    >
      {open ? (
        <MealPanel
          meal={meal}
          recipeId={recipeId}
          onClose={() => onOpenChange(false)}
        />
      ) : null}
    </DrawerShell>
  )
}

function MealPanel({
  meal,
  recipeId,
  onClose
}: {
  meal?: FreezerMeal
  recipeId?: string
  onClose: () => void
}) {
  const { t } = useTranslation()
  const recipes = useQuery(recipesQueryOptions())
  const save = useSaveFreezerMeal()

  if (recipes.isPending) {
    return (
      <p className="p-4 text-muted-foreground text-sm">{t('common.loading')}</p>
    )
  }

  if (recipes.isError) {
    return (
      <div
        role="alert"
        className="grid justify-items-start gap-3 p-4 text-sm"
      >
        <p>{t('freezer.mealDrawer.recipesFailed')}</p>
        <Button
          variant="outline"
          onClick={() => void recipes.refetch()}
        >
          {t('common.retry')}
        </Button>
      </div>
    )
  }

  return (
    <MealForm
      meal={meal}
      initialRecipeId={recipeId}
      recipes={recipes.data}
      saveFailed={save.isError}
      offline={isNetworkFailure(save.error)}
      plannedBox={problemCode(save.error) === 'plannedMeal'}
      onCancel={onClose}
      onSubmit={async ({ input, count }) => {
        try {
          await save.mutateAsync(
            meal
              ? {
                  id: meal.id,
                  input
                }
              : {
                  input,
                  count
                }
          )
          onClose()
        } catch {
          // Shown through save.isError.
        }
      }}
    />
  )
}
