import { createFileRoute } from '@tanstack/react-router'
import { ShoppingPage } from '@/features/shopping/ShoppingPage'

type ShoppingSearch = {
  /** The list to show; the next one to shop for when left out. */
  list?: string
}

export const Route = createFileRoute('/_authenticated/shopping')({
  validateSearch: (search: Record<string, unknown>): ShoppingSearch =>
    typeof search.list === 'string'
      ? {
          list: search.list
        }
      : {},
  component: ShoppingRoute
})

function ShoppingRoute() {
  const { list } = Route.useSearch()
  const navigate = Route.useNavigate()
  return (
    <ShoppingPage
      listId={list}
      onSelectList={(listId) =>
        navigate({
          search: {
            list: listId
          },
          replace: true
        })
      }
    />
  )
}
