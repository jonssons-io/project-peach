import type { AnyFieldApi } from '@tanstack/react-form'
import { type ReactNode, useId } from 'react'
import { cn } from '@/lib/utils'
import { fieldError, InfoTooltip, RequiredMark } from './Field'

type RadioGroupFieldProps = {
  /** A TanStack Form field whose value is one of the options' values. */
  field: AnyFieldApi
  label: string
  /** A small icon before the label, e.g. to match how a list shows it. */
  icon?: ReactNode
  required?: boolean
  info?: ReactNode
  assistiveText?: ReactNode
  options: readonly {
    value: string
    label: string
    /** A small icon before the option's label. */
    icon?: ReactNode
    /** A short line under the option's label. */
    description?: string
    /** Can't be picked; the description should say why. */
    disabled?: boolean
  }[]
  /** Lays the options out in this many columns. Default: one per row. */
  columns?: 1 | 2 | 3
  /** Plain radio buttons side by side, without the cards. */
  plain?: boolean
}

const columnClass = {
  1: 'grid-cols-1',
  2: 'grid-cols-2',
  3: 'grid-cols-3'
} as const

/**
 * A group of radio buttons drawn as selectable cards, or `plain`, labelled as
 * a group.
 */
export function RadioGroupField({
  field,
  label,
  icon,
  required = false,
  info,
  assistiveText,
  options,
  columns = 1,
  plain = false
}: RadioGroupFieldProps) {
  const id = useId()
  const descriptionId = `${id}-description`
  const error = fieldError(field)
  const description = error ?? assistiveText

  return (
    <fieldset
      className="grid gap-1.5"
      // The label sits in a row with the info icon, so it can't be a
      // <legend> (that must be the fieldset's first child).
      aria-labelledby={`${id}-label`}
      aria-describedby={description ? descriptionId : undefined}
    >
      <div className="flex items-center gap-1.5">
        <span
          id={`${id}-label`}
          className="flex items-center gap-1.5 font-medium text-sm"
        >
          {icon ? <span className="[&_svg]:size-4">{icon}</span> : null}
          <span>
            {label}
            {required ? <RequiredMark /> : null}
          </span>
        </span>
        {info ? <InfoTooltip label={label}>{info}</InfoTooltip> : null}
      </div>
      <div
        className={cn(
          plain
            ? 'flex flex-wrap gap-x-6'
            : [
                'grid gap-2',
                columnClass[columns]
              ]
        )}
      >
        {options.map((option) => (
          <label
            key={option.value}
            className={cn(
              'flex cursor-pointer items-start gap-2 rounded-md border bg-background px-3 py-2 text-sm has-checked:border-primary has-focus-visible:ring-[3px] has-focus-visible:ring-ring/50 dark:bg-input/30',
              plain &&
                'border-transparent bg-transparent px-2 dark:bg-transparent has-checked:border-transparent',
              option.disabled && 'cursor-not-allowed opacity-60'
            )}
          >
            <input
              type="radio"
              name={field.name}
              value={option.value}
              required={required}
              disabled={option.disabled}
              aria-invalid={error ? true : undefined}
              checked={field.state.value === option.value}
              onBlur={field.handleBlur}
              onChange={() => field.handleChange(option.value)}
              className="mt-0.5 cursor-pointer accent-primary outline-none disabled:cursor-not-allowed"
            />
            <span className="grid gap-0.5">
              <span className="flex items-center gap-1.5 font-medium [&_svg]:size-4">
                {option.icon}
                {option.label}
              </span>
              {option.description ? (
                <span className="text-muted-foreground text-xs">
                  {option.description}
                </span>
              ) : null}
            </span>
          </label>
        ))}
      </div>
      {description ? (
        <p
          id={descriptionId}
          className={cn(
            'text-xs',
            error ? 'text-destructive' : 'text-muted-foreground'
          )}
        >
          {description}
        </p>
      ) : null}
    </fieldset>
  )
}
