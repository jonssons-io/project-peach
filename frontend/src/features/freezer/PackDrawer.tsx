import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { isNetworkFailure } from '@/api/problem'
import { DrawerShell } from '@/components/drawer/DrawerShell'
import { Button } from '@/components/ui/button'
import { ingredientsQueryOptions } from '@/features/ingredients/api'
import { useUnusedIngredient } from '@/features/recipes/usage'
import { type FreezerPack, useSaveFreezerPack } from './api'
import { PackForm } from './PackForm'

type PackDrawerProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** The pack to edit. Leave out to add new packs. */
  pack?: FreezerPack
  /** Preselects the ingredient of new packs. */
  ingredientId?: string
}

/** Adds packs to the freezer, or edits one, in a drawer. */
export function PackDrawer({
  open,
  onOpenChange,
  pack,
  ingredientId
}: PackDrawerProps) {
  const { t } = useTranslation()
  return (
    <DrawerShell
      open={open}
      onOpenChange={onOpenChange}
      title={
        pack
          ? t('freezer.packDrawer.titleEdit')
          : t('freezer.packDrawer.titleAdd')
      }
      description={
        pack
          ? t('freezer.packDrawer.descriptionEdit')
          : t('freezer.packDrawer.descriptionAdd')
      }
    >
      {open ? (
        <PackPanel
          pack={pack}
          ingredientId={ingredientId}
          onClose={() => onOpenChange(false)}
        />
      ) : null}
    </DrawerShell>
  )
}

function PackPanel({
  pack,
  ingredientId,
  onClose
}: {
  pack?: FreezerPack
  ingredientId?: string
  onClose: () => void
}) {
  const { t } = useTranslation()
  const ingredients = useQuery(ingredientsQueryOptions())
  const unusedIngredient = useUnusedIngredient()
  const save = useSaveFreezerPack()

  if (ingredients.isPending) {
    return (
      <p className="p-4 text-muted-foreground text-sm">{t('common.loading')}</p>
    )
  }

  if (ingredients.isError) {
    return (
      <div
        role="alert"
        className="grid justify-items-start gap-3 p-4 text-sm"
      >
        <p>{t('freezer.packDrawer.ingredientsFailed')}</p>
        <Button
          variant="outline"
          onClick={() => void ingredients.refetch()}
        >
          {t('common.retry')}
        </Button>
      </div>
    )
  }

  return (
    <PackForm
      pack={pack}
      initialIngredientId={ingredientId}
      ingredients={ingredients.data}
      unusedIngredient={unusedIngredient}
      saveFailed={save.isError}
      offline={isNetworkFailure(save.error)}
      onCancel={onClose}
      onSubmit={async ({ input, count }) => {
        try {
          await save.mutateAsync(
            pack
              ? {
                  id: pack.id,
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
