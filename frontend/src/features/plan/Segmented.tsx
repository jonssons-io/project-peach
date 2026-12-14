import type { ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

/**
 * A group of exclusive choices drawn as one control: a track with the chosen
 * option raised on it. For switching how the page looks, not for a form.
 */
export function Segmented<T extends string>({
  legend,
  value,
  options,
  onChange
}: {
  /** Names the group for screen readers. */
  legend: string
  value: T
  options: {
    value: T
    label: string
    icon?: ReactNode
  }[]
  onChange: (value: T) => void
}) {
  return (
    <fieldset className="m-0 inline-flex min-w-0 gap-0.5 rounded-lg border-0 bg-muted p-1">
      <legend className="sr-only">{legend}</legend>
      {options.map((option) => (
        <Button
          key={option.value}
          variant="ghost"
          size="sm"
          aria-pressed={value === option.value}
          className={cn(
            'h-7 rounded-md px-3 hover:bg-transparent',
            value === option.value
              ? 'bg-background text-foreground shadow-sm hover:bg-background dark:bg-background dark:hover:bg-background'
              : 'text-muted-foreground hover:text-foreground dark:hover:bg-transparent'
          )}
          onClick={() => onChange(option.value)}
        >
          {option.icon}
          {option.label}
        </Button>
      ))}
    </fieldset>
  )
}
