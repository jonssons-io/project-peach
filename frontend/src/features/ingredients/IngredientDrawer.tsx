import { useQuery } from '@tanstack/react-query'
import { isConflict } from '@/api/problem'
import { DrawerShell } from '@/components/drawer/DrawerShell'
import { Button } from '@/components/ui/button'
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
import { duplicateIngredientMessage, isDuplicateNameConflict } from './labels'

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
  return (
    <DrawerShell
      open={open}
      onOpenChange={onOpenChange}
      title={ingredient ? 'Redigera ingrediens' : 'Ny ingrediens'}
      description={
        ingredient
          ? 'Ändringen gäller i alla recept som använder den.'
          : 'Ingredienslistan delas av hela hushållet.'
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
  const categories = useQuery(storeCategoriesQueryOptions())
  const ingredients = useQuery(ingredientsQueryOptions())
  const save = useSaveIngredient()
  const createCategory = useCreateStoreCategory()
  const families = useQuery(proteinFamiliesQueryOptions())
  const saveFamily = useSaveProteinFamily()

  if (categories.isPending || ingredients.isPending || families.isPending) {
    return <p className="p-4 text-muted-foreground text-sm">Laddar…</p>
  }

  if (categories.isError || ingredients.isError || families.isError) {
    return (
      <div
        role="alert"
        className="grid justify-items-start gap-3 p-4 text-sm"
      >
        <p>Det gick inte att hämta kategorierna och proteinfamiljerna.</p>
        <Button
          variant="outline"
          onClick={() => {
            void categories.refetch()
            void ingredients.refetch()
            void families.refetch()
          }}
        >
          Försök igen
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
          ? isConflict(save.error) &&
            isDuplicateNameConflict(ingredient, save.variables.input)
            ? duplicateIngredientMessage(save.variables.input.name)
            : 'Det gick inte att spara. Försök igen.'
          : undefined
      }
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
