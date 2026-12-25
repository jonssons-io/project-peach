import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { DrawerShell } from '@/components/drawer/DrawerShell'
import { Button } from '@/components/ui/button'
import {
  ingredientsQueryOptions,
  proteinFamiliesQueryOptions
} from '@/features/ingredients/api'
import { recipeQueryOptions, recipesQueryOptions } from '@/features/recipes/api'
import { RecipeView } from '@/features/recipes/RecipePane'

export type RecipeDrawerTarget = {
  recipeId: string
  /** The plan day's servings, so the amounts match what is planned. */
  servings?: number
  /** E.g. "Tis 15 dec". */
  description?: string
}

/**
 * A recipe from the plan, read in a drawer so the plan stays where it is
 * (#67). A side recipe opens in the same drawer.
 */
export function RecipeDrawer({
  open,
  target,
  onOpenChange
}: {
  open: boolean
  target?: RecipeDrawerTarget
  onOpenChange: (open: boolean) => void
}) {
  const { t } = useTranslation()
  // A side recipe, or a side's main, replaces the target until the drawer
  // opens again.
  const [opened, setOpened] = useState<{
    recipeId: string
    /** What a side is made for, with its main; a main has its own. */
    servings?: number
  }>()
  const { recipeId, servings } = opened ?? target ?? {}
  const recipe = useQuery({
    ...recipeQueryOptions(recipeId ?? ''),
    enabled: !!recipeId
  })
  const ingredients = useQuery(ingredientsQueryOptions())
  const families = useQuery(proteinFamiliesQueryOptions())
  const recipes = useQuery(recipesQueryOptions())
  const setOpen = (next: boolean) => {
    if (!next) setOpened(undefined)
    onOpenChange(next)
  }

  return (
    <DrawerShell
      open={open}
      onOpenChange={setOpen}
      title={recipe.data?.name ?? t('planForms.recipeDrawer.titleFallback')}
      // A recipe opened from the target: a side, or a side's main (#73).
      description={
        opened
          ? recipe.data?.isSide
            ? t('planForms.recipeDrawer.side')
            : undefined
          : target?.description
      }
    >
      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {recipe.isPending || ingredients.isPending ? (
          <p className="text-muted-foreground text-sm">
            {t('planForms.recipeDrawer.loading')}
          </p>
        ) : recipe.isError || ingredients.isError ? (
          <div
            role="alert"
            className="grid justify-items-start gap-3 text-sm"
          >
            <p>{t('planForms.recipeDrawer.loadFailed')}</p>
            <Button
              variant="outline"
              onClick={() => {
                void recipe.refetch()
                void ingredients.refetch()
              }}
            >
              {t('common.retry')}
            </Button>
          </div>
        ) : (
          <RecipeView
            key={recipe.data.id}
            recipe={recipe.data}
            ingredients={ingredients.data}
            families={families.data ?? []}
            recipes={recipes.data ?? []}
            initialServings={servings}
            onOpenRecipe={(id, sideServings) =>
              setOpened({
                recipeId: id,
                servings: sideServings
              })
            }
          />
        )}
      </div>
    </DrawerShell>
  )
}
