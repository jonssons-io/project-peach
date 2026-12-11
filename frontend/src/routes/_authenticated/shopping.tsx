import { useQueryClient } from '@tanstack/react-query'
import { createFileRoute } from '@tanstack/react-router'
import { reloadApp } from '@/features/offline/OfflineStart'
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
  const queryClient = useQueryClient()
  const offline = Route.useRouteContext({
    select: (context) => context.offline
  })
  return (
    <ShoppingPage
      listId={list}
      onRetry={offline ? () => reloadApp(queryClient) : undefined}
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
