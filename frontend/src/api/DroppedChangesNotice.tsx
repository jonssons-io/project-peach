import { useTranslation } from 'react-i18next'
import { Button } from '@/components/ui/button'
import { useDroppedChanges } from './change-queue'

/**
 * The one notice for queued changes that were dropped (#314): the server
 * turned them down, or they couldn't be sent. One sentence for each kind of
 * change, each once, and one "Stäng".
 */
export function DroppedChangesNotice() {
  const { t } = useTranslation()
  const { sentences, dismiss } = useDroppedChanges()
  if (sentences.length === 0) return null
  return (
    <div
      role="status"
      className="flex items-start gap-2 rounded-lg bg-muted px-4 py-3 text-sm"
    >
      <div className="grid flex-1 gap-1">
        {sentences.map((sentence) => (
          <p key={sentence}>{t(sentence)}</p>
        ))}
      </div>
      <Button
        size="sm"
        variant="outline"
        className="-my-1 shrink-0"
        onClick={dismiss}
      >
        {t('common.close')}
      </Button>
    </div>
  )
}
