import { useQuery } from '@tanstack/react-query'
import { getStatusOptions } from '@/api/generated/@tanstack/react-query.gen'

/** Shows the status value the backend read from its database. */
export function StatusPage() {
  const { data, isPending, isError } = useQuery(getStatusOptions())

  return (
    <section>
      <h1>Foodie</h1>
      {isPending ? (
        <p>Loading status…</p>
      ) : isError ? (
        <p role="alert">Could not reach the backend.</p>
      ) : (
        <p>
          Backend status:{' '}
          <strong data-testid="status-value">{data.value}</strong>
        </p>
      )}
    </section>
  )
}
