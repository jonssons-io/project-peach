import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle
} from '@/components/ui/dialog'
import type { Leaving } from './household-choice'

const list = (names: string[]) =>
  names.length <= 1
    ? (names[0] ?? '')
    : `${names.slice(0, -1).join(', ')} och ${names[names.length - 1]}`

/** What joining does to the user's other households, in words. */
export function leavingText(leaving: Leaving): string {
  const parts: string[] = []
  const deleted = leaving.deleted.map((h) => h.name)
  const left = leaving.left.map((h) => h.name)
  if (deleted.length === 1) {
    parts.push(
      `Ditt nuvarande hushåll ${deleted[0]} och allt i det tas bort. Det går inte att ångra.`
    )
  } else if (deleted.length > 1) {
    parts.push(
      `Dina hushåll ${list(deleted)} och allt i dem tas bort. Det går inte att ångra.`
    )
  }
  if (left.length > 0) {
    parts.push(`Du lämnar ${list(left)}, som finns kvar för de andra.`)
  }
  if (parts.length === 0) {
    parts.push('Ni delar planering, recept och inköpslistor.')
  }
  return parts.join(' ')
}

type JoinHouseholdDialogProps = {
  title: string
  /** The first sentence, before what happens to the other households. */
  intro: string
  leaving: Leaving
  confirmLabel: string
  declineLabel: string
  pendingDeclineLabel: string
  busy: 'confirm' | 'decline' | null
  error?: string
  onConfirm: () => void
  onDecline: () => void
  /** ✕ or Esc, without an answer. */
  onClose: () => void
}

/**
 * Asks before moving into another household (#148), from a join link or
 * after joining was left halfway. Red when a household will be deleted.
 */
export function JoinHouseholdDialog({
  title,
  intro,
  leaving,
  confirmLabel,
  declineLabel,
  pendingDeclineLabel,
  busy,
  error,
  onConfirm,
  onDecline,
  onClose
}: JoinHouseholdDialogProps) {
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open && !busy) onClose()
      }}
    >
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>
            {intro} {leavingText(leaving)}
          </DialogDescription>
        </DialogHeader>
        {error ? (
          <p
            role="alert"
            className="text-destructive text-sm"
          >
            {error}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button
            variant="outline"
            disabled={busy !== null}
            onClick={onDecline}
          >
            {busy === 'decline' ? pendingDeclineLabel : declineLabel}
          </Button>
          <Button
            variant={leaving.deleted.length > 0 ? 'destructive' : 'default'}
            disabled={busy !== null}
            onClick={onConfirm}
          >
            {busy === 'confirm' ? 'Går med…' : confirmLabel}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  )
}
