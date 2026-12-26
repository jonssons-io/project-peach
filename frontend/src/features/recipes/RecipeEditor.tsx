import { useOrganization } from '@clerk/react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { Button } from '@/components/ui/button'
import {
  ingredientsQueryOptions,
  proteinFamiliesQueryOptions
} from '@/features/ingredients/api'
import {
  DEFAULT_SETTINGS,
  settingsQueryOptions
} from '@/features/settings/settings'
import {
  type Recipe,
  type RecipeDraft,
  recipesQueryOptions,
  useSaveRecipe
} from './api'
import { recipeSaveErrorMessage } from './labels'
import { allSpecialTags } from './protein'
import { RecipeForm } from './RecipeForm'

type RecipeEditorProps = {
  /** The recipe to edit. Leave out to add a new one. */
  recipe?: Recipe
  /** A recipe read from a link, to review as a new recipe (#249). */
  draft?: RecipeDraft
  /** Called with the name as it's typed. */
  onNameChange?: (name: string) => void
  /** See RecipeForm. */
  pendingFavourite?: boolean
  onCancel: () => void
  /** Called with the saved recipe. */
  onSaved: (recipe: Recipe) => void
}

/**
 * The recipe form with the data it needs (the ingredient and recipe lists,
 * and the household's default servings for a new recipe), saving through
 * the API.
 * It fills its container: the fields scroll and the buttons stay at the
 * bottom.
 */
export function RecipeEditor({
  recipe,
  draft,
  onNameChange,
  pendingFavourite,
  onCancel,
  onSaved
}: RecipeEditorProps) {
  const { t } = useTranslation()
  const ingredients = useQuery(ingredientsQueryOptions())
  // Optional extras: the form works without them.
  const families = useQuery(proteinFamiliesQueryOptions())
  // For the side picker: without it, only the sides can't be picked.
  const recipes = useQuery(recipesQueryOptions())
  const { organization } = useOrganization()
  const settings = useQuery({
    ...settingsQueryOptions(organization?.id ?? ''),
    // Only a new recipe needs the household's default servings.
    enabled: !recipe && organization != null
  })
  const save = useSaveRecipe()

  if (
    ingredients.isPending ||
    recipes.isLoading ||
    (settings.isLoading && !recipe)
  ) {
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
        <p>{t('recipes.editor.ingredientsFailed')}</p>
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
    <RecipeForm
      recipe={recipe}
      draft={draft}
      pendingFavourite={pendingFavourite}
      ingredients={ingredients.data}
      recipes={recipes.data ?? []}
      families={families.data ?? []}
      knownTags={allSpecialTags(recipes.data ?? [])}
      defaultServings={
        settings.data?.defaultServings ?? DEFAULT_SETTINGS.defaultServings
      }
      saveError={
        save.isError
          ? recipeSaveErrorMessage(save.error, save.variables?.input.name ?? '')
          : undefined
      }
      onNameChange={onNameChange}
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
