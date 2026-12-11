import type { AnyFieldApi } from '@tanstack/react-form'
import { type ReactNode, useId } from 'react'
import { cn } from '@/lib/utils'
import { fieldError, InfoTooltip, RequiredMark } from './Field'

type CheckboxGroupFieldProps = {
  /** A TanStack Form field whose value is the checked options' values. */
  field: AnyFieldApi
  label: string
  required?: boolean
  info?: ReactNode
  assistiveText?: ReactNode
  options: readonly {
    value: string
    label: string
    /** A short line under the option's label. */
    description?: string
  }[]
}

/**
 * A group of checkboxes drawn as selectable cards, labelled as a group:
 * like RadioGroupField, but any number can be checked.
 */
export function CheckboxGroupField({
  field,
  label,
  required = false,
  info,
  assistiveText,
  options
}: CheckboxGroupFieldProps) {
  const id = useId()
  const descriptionId = `${id}-description`
  const error = fieldError(field)
  const description = error ?? assistiveText
  const checked = field.state.value as string[]

  return (
    <fieldset
      className="grid gap-1.5"
      aria-labelledby={`${id}-label`}
      aria-describedby={description ? descriptionId : undefined}
    >
      <div className="flex items-center gap-1.5">
        <span
          id={`${id}-label`}
          className="font-medium text-sm"
        >
          {label}
          {required ? <RequiredMark /> : null}
        </span>
        {info ? <InfoTooltip label={label}>{info}</InfoTooltip> : null}
      </div>
      <div className="grid gap-2">
        {options.map((option) => (
          <label
            key={option.value}
            className="flex cursor-pointer items-start gap-2 rounded-md border bg-background px-3 py-2 text-sm has-checked:border-primary has-focus-visible:ring-[3px] has-focus-visible:ring-ring/50 dark:bg-input/30"
          >
            <input
              type="checkbox"
              name={field.name}
              value={option.value}
              aria-invalid={error ? true : undefined}
              checked={checked.includes(option.value)}
              onBlur={field.handleBlur}
              onChange={(event) =>
                field.handleChange(
                  event.target.checked
                    ? [
                        ...checked,
                        option.value
                      ]
                    : checked.filter((value) => value !== option.value)
                )
              }
              className="mt-0.5 size-4 cursor-pointer accent-primary outline-none"
            />
            <span className="grid gap-0.5">
              <span className="font-medium">{option.label}</span>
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
