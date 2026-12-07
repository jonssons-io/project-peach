// The ingredient's visual language, shared by the list and the form: a
// green leaf for fresh, a blue snowflake for the freezer, a clock for
// thawing ahead.
import { ClockIcon, LeafIcon, SnowflakeIcon } from 'lucide-react'
import type { ComponentProps } from 'react'
import { cn } from '@/lib/utils'

type IconProps = ComponentProps<typeof LeafIcon>

export const FRESH_TEXT = 'text-green-700 dark:text-green-400'
export const FROZEN_TEXT = 'text-sky-700 dark:text-sky-400'

export function FreshIcon({ className, ...props }: IconProps) {
  return (
    <LeafIcon
      aria-hidden
      className={cn(FRESH_TEXT, className)}
      {...props}
    />
  )
}

export function FrozenIcon({ className, ...props }: IconProps) {
  return (
    <SnowflakeIcon
      aria-hidden
      className={cn(FROZEN_TEXT, className)}
      {...props}
    />
  )
}

export function ThawIcon({ className, ...props }: IconProps) {
  return (
    <ClockIcon
      aria-hidden
      className={cn('text-muted-foreground', className)}
      {...props}
    />
  )
}
