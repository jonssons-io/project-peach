import { type ReactNode, useId } from 'react'
import { cn } from '@/lib/utils'

type ButtonGroupProps<T extends string> = {
  /** Names the group for screen readers. Or use `labelledBy`. */
  legend?: string
  /** The id of a visible label that names the group. */
  labelledBy?: string
  describedBy?: string
  value: T
  options: readonly {
    value: T
    label: ReactNode
  }[]
  onChange: (value: T) => void
  onBlur?: () => void
}

/**
 * Exclusive choices as buttons joined in one frame, the chosen one filled:
 * Lista, Handla and Inventera on the shopping page, Nej and Ja in a form.
 * They are radio buttons, so the arrow keys move between them.
 */
export function ButtonGroup<T extends string>({
  legend,
  labelledBy,
  describedBy,
  value,
  options,
  onChange,
  onBlur
}: ButtonGroupProps<T>) {
  const name = useId()
  return (
    <fieldset
      aria-labelledby={labelledBy}
      aria-describedby={describedBy}
      className="inline-flex shrink-0 rounded-lg border p-0.5"
    >
      {legend ? <legend className="sr-only">{legend}</legend> : null}
      {options.map((option) => (
        <label
          key={option.value}
          className={cn(
            'relative cursor-pointer rounded-md px-3 py-1 font-medium text-sm transition-colors has-focus-visible:ring-[3px] has-focus-visible:ring-ring/50',
            value === option.value
              ? 'bg-primary text-primary-foreground'
              : 'text-muted-foreground hover:text-foreground'
          )}
        >
          <input
            type="radio"
            name={name}
            className="sr-only"
            checked={value === option.value}
            onBlur={onBlur}
            onChange={() => onChange(option.value)}
          />
          {option.label}
        </label>
      ))}
    </fieldset>
  )
}
