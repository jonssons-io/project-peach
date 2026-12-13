import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { getStatusOptions } from '@/api/generated/@tanstack/react-query.gen'

/** Shows the status value the backend read from its database. */
export function StatusPage() {
  const { t } = useTranslation()
  const { data, isPending, isError } = useQuery(getStatusOptions())

  return (
    <section>
      <h1>{t('app.name')}</h1>
      {isPending ? (
        <p>{t('status.loading')}</p>
      ) : isError ? (
        <p role="alert">{t('status.unreachable')}</p>
      ) : (
        <p>
          {t('status.backendStatus')}{' '}
          <strong data-testid="status-value">{data.value}</strong>
        </p>
      )}
    </section>
  )
}
