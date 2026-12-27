import { createFileRoute } from '@tanstack/react-router'
import { FreezerPage } from '@/features/freezer/FreezerPage'

type FreezerSearch = {
  /**
   * The ingredient to mark and scroll to. The monthly freezer reminder links
   * here (#393). One that isn't in the freezer marks nothing.
   */
  ingredient?: string
}

export const Route = createFileRoute('/_authenticated/freezer')({
  validateSearch: (search: Record<string, unknown>): FreezerSearch =>
    typeof search.ingredient === 'string'
      ? {
          ingredient: search.ingredient
        }
      : {},
  component: FreezerRoute
})

function FreezerRoute() {
  const { ingredient } = Route.useSearch()
  return <FreezerPage highlightIngredientId={ingredient} />
}
