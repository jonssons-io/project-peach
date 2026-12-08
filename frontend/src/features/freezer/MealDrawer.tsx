import { useQuery } from '@tanstack/react-query'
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
  return (
    <DrawerShell
      open={open}
      onOpenChange={onOpenChange}
      title={meal ? 'Redigera färdig rätt' : 'Lägg en färdig rätt i frysen'}
      description={
        meal
          ? 'Ändra antalet portioner.'
          : 'En lagad rätt, nedfryst i en eller flera lådor.'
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
  const recipes = useQuery(recipesQueryOptions())
  const save = useSaveFreezerMeal()

  if (recipes.isPending) {
    return <p className="p-4 text-muted-foreground text-sm">Laddar…</p>
  }

  if (recipes.isError) {
    return (
      <div
        role="alert"
        className="grid justify-items-start gap-3 p-4 text-sm"
      >
        <p>Det gick inte att hämta recepten.</p>
        <Button
          variant="outline"
          onClick={() => void recipes.refetch()}
        >
          Försök igen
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
