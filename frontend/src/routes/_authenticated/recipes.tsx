import { createFileRoute, Outlet, useMatch } from '@tanstack/react-router'
import {
  type RecipePaneTarget,
  RecipesPage
} from '@/features/recipes/RecipesPage'

/**
 * The recipe list, with the open recipe (or a new one) in a pane beside it.
 * The child routes only pick what the pane shows, so the list stays mounted
 * and the pane can slide in and out.
 */
export const Route = createFileRoute('/_authenticated/recipes')({
  component: RecipesRoute
})

function RecipesRoute() {
  const recipe = useMatch({
    from: '/_authenticated/recipes/$recipeId',
    shouldThrow: false
  })
  const isNew = useMatch({
    from: '/_authenticated/recipes/new',
    shouldThrow: false
  })

  let pane: RecipePaneTarget | null = null
  if (isNew) {
    pane = {
      kind: 'new'
    }
  } else if (recipe) {
    pane = {
      kind: 'recipe',
      recipeId: recipe.params.recipeId,
      editing: recipe.search.edit === true
    }
  }

  return (
    <>
      <RecipesPage pane={pane} />
      <Outlet />
    </>
  )
}
