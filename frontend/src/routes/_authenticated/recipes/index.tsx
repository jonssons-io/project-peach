import { createFileRoute } from '@tanstack/react-router'

// The list alone: the layout route (recipes.tsx) renders it.
export const Route = createFileRoute('/_authenticated/recipes/')({
  component: () => null
})
