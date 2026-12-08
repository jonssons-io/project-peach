import { createFileRoute } from '@tanstack/react-router'

type RecipeSearch = {
  /** Shows the recipe's form in the pane instead of the recipe. */
  edit?: true
}

// Opens a recipe in the pane; the layout route (recipes.tsx) renders it.
export const Route = createFileRoute('/_authenticated/recipes/$recipeId')({
  validateSearch: (search: Record<string, unknown>): RecipeSearch =>
    search.edit === true || search.edit === 'true'
      ? {
          edit: true
        }
      : {},
  component: () => null
})
