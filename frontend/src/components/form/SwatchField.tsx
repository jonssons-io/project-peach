import type { AnyFieldApi } from '@tanstack/react-form'
import { CheckIcon } from 'lucide-react'
import { type ReactNode, useId } from 'react'
import { cn } from '@/lib/utils'
import { fieldError, InfoTooltip, RequiredMark } from './Field'

type SwatchFieldProps = {
  /** A TanStack Form field whose value is one of the options' values. */
  field: AnyFieldApi
  label: string
  required?: boolean
  info?: ReactNode
  assistiveText?: ReactNode
  options: readonly {
    value: string
    /** Read out and shown on hover; the swatch itself has no text. */
    label: string
    /** A CSS colour. */
    color: string
  }[]
}

/**
 * A choice of colour: a row of round swatches that work as radio buttons.
 * The chosen colour's name shows next to the label.
 */
export function SwatchField({
  field,
  label,
  required = false,
  info,
  assistiveText,
  options
}: SwatchFieldProps) {
  const id = useId()
  const descriptionId = `${id}-description`
  const error = fieldError(field)
  const description = error ?? assistiveText
  const chosen = options.find((option) => option.value === field.state.value)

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
        {chosen ? (
          <span
            aria-hidden="true"
            className="text-muted-foreground text-sm"
          >
            · {chosen.label}
          </span>
        ) : null}
      </div>
      <div className="flex flex-wrap gap-2">
        {options.map((option) => {
          const checked = field.state.value === option.value
          return (
            <label
              key={option.value}
              title={option.label}
              className="relative grid size-8 cursor-pointer place-items-center rounded-full ring-offset-2 ring-offset-background has-checked:ring-2 has-checked:ring-foreground has-focus-visible:ring-[3px] has-focus-visible:ring-ring/50"
              style={{
                backgroundColor: option.color
              }}
            >
              <input
                type="radio"
                name={field.name}
                value={option.value}
                aria-label={option.label}
                checked={checked}
                onBlur={field.handleBlur}
                onChange={() => field.handleChange(option.value)}
                className="sr-only"
              />
              <CheckIcon
                aria-hidden="true"
                className={cn('size-4 text-white', !checked && 'hidden')}
              />
            </label>
          )
        })}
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
