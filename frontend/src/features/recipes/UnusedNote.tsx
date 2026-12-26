import { TriangleAlertIcon } from 'lucide-react'
import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

/** Says that something is never planned, and why (#384). Only a warning. */
export function UnusedNote({
  className,
  children
}: {
  className?: string
  children: ReactNode
}) {
  return (
    <p
      className={cn(
        'flex items-start gap-1.5 text-amber-700 text-sm dark:text-amber-300',
        className
      )}
    >
      <TriangleAlertIcon
        aria-hidden
        className="mt-0.5 size-4 shrink-0"
      />
      <span className="min-w-0 break-words">{children}</span>
    </p>
  )
}
