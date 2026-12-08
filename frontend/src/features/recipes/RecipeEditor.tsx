import { useOrganization } from '@clerk/react'
import { useQuery } from '@tanstack/react-query'
import { Button } from '@/components/ui/button'
import { ingredientsQueryOptions } from '@/features/ingredients/api'
import {
  DEFAULT_SETTINGS,
  settingsQueryOptions
} from '@/features/settings/settings'
import { type Recipe, useSaveRecipe } from './api'
import { RecipeForm } from './RecipeForm'

type RecipeEditorProps = {
  /** The recipe to edit. Leave out to add a new one. */
  recipe?: Recipe
  onCancel: () => void
  /** Called with the saved recipe. */
  onSaved: (recipe: Recipe) => void
}

/**
 * The recipe form with the data it needs (the ingredient list, and the
 * household's default servings for a new recipe), saving through the API.
 * It fills its container: the fields scroll and the buttons stay at the
 * bottom.
 */
export function RecipeEditor({ recipe, onCancel, onSaved }: RecipeEditorProps) {
  const ingredients = useQuery(ingredientsQueryOptions())
  const { organization } = useOrganization()
  const settings = useQuery({
    ...settingsQueryOptions(organization?.id ?? ''),
    // Only a new recipe needs the household's default servings.
    enabled: !recipe && organization != null
  })
  const save = useSaveRecipe()

  if (ingredients.isPending || (settings.isLoading && !recipe)) {
    return <p className="p-4 text-muted-foreground text-sm">Laddar…</p>
  }

  if (ingredients.isError) {
    return (
      <div
        role="alert"
        className="grid justify-items-start gap-3 p-4 text-sm"
      >
        <p>Det gick inte att hämta ingredienserna.</p>
        <Button
          variant="outline"
          onClick={() => void ingredients.refetch()}
        >
          Försök igen
        </Button>
      </div>
    )
  }

  return (
    <RecipeForm
      recipe={recipe}
      ingredients={ingredients.data}
      defaultServings={
        settings.data?.defaultServings ?? DEFAULT_SETTINGS.defaultServings
      }
      saveFailed={save.isError}
      onCancel={onCancel}
      onSubmit={async (input) => {
        try {
          const saved = await save.mutateAsync({
            id: recipe?.id,
            input
          })
          onSaved(saved)
        } catch {
          // Shown through save.isError.
        }
      }}
    />
  )
}
