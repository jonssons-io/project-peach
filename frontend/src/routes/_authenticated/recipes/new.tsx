import { createFileRoute } from '@tanstack/react-router'

// A new recipe's form in the pane; the layout route (recipes.tsx) renders it.
export const Route = createFileRoute('/_authenticated/recipes/new')({
  component: () => null
})
