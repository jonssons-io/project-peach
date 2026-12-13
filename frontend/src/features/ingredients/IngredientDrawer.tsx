import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { DrawerShell } from '@/components/drawer/DrawerShell'
import { Button } from '@/components/ui/button'
import { freezerPacksQueryOptions } from '@/features/freezer/api'
import { recipesQueryOptions } from '@/features/recipes/api'
import {
  type Ingredient,
  ingredientsQueryOptions,
  proteinFamiliesQueryOptions,
  storeCategoriesQueryOptions,
  useCreateStoreCategory,
  useSaveIngredient,
  useSaveProteinFamily
} from './api'
import { IngredientForm } from './IngredientForm'
import { type IngredientUsage, ingredientSaveErrorMessage } from './labels'

type IngredientDrawerProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** The ingredient to edit. Leave out to add a new one. */
  ingredient?: Ingredient
  /** Prefills the name of a new ingredient. */
  initialName?: string
  /** Called with the saved ingredient, e.g. to pick it in a recipe line. */
  onSaved?: (ingredient: Ingredient) => void
}

/** Adds or edits an ingredient in a drawer, saving through the API. */
export function IngredientDrawer({
  open,
  onOpenChange,
  ingredient,
  initialName,
  onSaved
}: IngredientDrawerProps) {
  const { t } = useTranslation()
  return (
    <DrawerShell
      open={open}
      onOpenChange={onOpenChange}
      title={
        ingredient
          ? t('ingredients.drawer.titleEdit')
          : t('ingredients.drawer.titleAdd')
      }
      description={
        ingredient
          ? t('ingredients.drawer.descriptionEdit')
          : t('ingredients.drawer.descriptionAdd')
      }
    >
      {open ? (
        <IngredientPanel
          ingredient={ingredient}
          initialName={initialName}
          onClose={() => onOpenChange(false)}
          onSaved={onSaved}
        />
      ) : null}
    </DrawerShell>
  )
}

function IngredientPanel({
  ingredient,
  initialName,
  onClose,
  onSaved
}: {
  ingredient?: Ingredient
  initialName?: string
  onClose: () => void
  onSaved?: (ingredient: Ingredient) => void
}) {
  const { t } = useTranslation()
  const categories = useQuery(storeCategoriesQueryOptions())
  const ingredients = useQuery(ingredientsQueryOptions())
  const save = useSaveIngredient()
  const createCategory = useCreateStoreCategory()
  const families = useQuery(proteinFamiliesQueryOptions())
  const saveFamily = useSaveProteinFamily()
  // Only an edit needs them, and the form works without them: the save's 409
  // says the same, so they don't hold the form up.
  const recipes = useQuery({
    ...recipesQueryOptions(),
    enabled: ingredient !== undefined
  })
  const freezer = useQuery({
    ...freezerPacksQueryOptions(),
    enabled: ingredient !== undefined
  })
  const usage: IngredientUsage | undefined =
    ingredient && recipes.isSuccess && freezer.isSuccess
      ? {
          recipes: recipes.data.filter((recipe) =>
            recipe.lines.some((line) => line.ingredientId === ingredient.id)
          ).length,
          packs:
            freezer.data.find((group) => group.ingredientId === ingredient.id)
              ?.packs.length ?? 0
        }
      : undefined

  if (categories.isPending || ingredients.isPending || families.isPending) {
    return (
      <p className="p-4 text-muted-foreground text-sm">{t('common.loading')}</p>
    )
  }

  if (categories.isError || ingredients.isError || families.isError) {
    return (
      <div
        role="alert"
        className="grid justify-items-start gap-3 p-4 text-sm"
      >
        <p>{t('ingredients.drawer.loadFailed')}</p>
        <Button
          variant="outline"
          onClick={() => {
            void categories.refetch()
            void ingredients.refetch()
            void families.refetch()
          }}
        >
          {t('common.retry')}
        </Button>
      </div>
    )
  }

  return (
    <IngredientForm
      ingredient={ingredient}
      initialName={initialName}
      categories={categories.data}
      existingNames={ingredients.data.map((i) => i.name)}
      saveError={
        save.isError
          ? ingredientSaveErrorMessage(
              save.error,
              ingredient,
              save.variables.input
            )
          : undefined
      }
      usage={usage}
      onCancel={onClose}
      onCreateCategory={(name) =>
        createCategory.mutateAsync({
          name
        })
      }
      families={families.data}
      onSaveFamily={(input, id) =>
        saveFamily.mutateAsync({
          id,
          input
        })
      }
      onSubmit={async (input) => {
        try {
          const saved = await save.mutateAsync({
            id: ingredient?.id,
            input
          })
          onSaved?.(saved)
          onClose()
        } catch {
          // Shown through save.isError.
        }
      }}
    />
  )
}
