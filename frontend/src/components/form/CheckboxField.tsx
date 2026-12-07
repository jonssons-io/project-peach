import type { AnyFieldApi } from '@tanstack/react-form'
import type { ReactNode } from 'react'
import { useId } from 'react'
import { cn } from '@/lib/utils'
import { fieldError, InfoTooltip, RequiredMark } from './Field'

type CheckboxFieldProps = {
  /** A TanStack Form field with a boolean value. */
  field: AnyFieldApi
  label: string
  /** A small icon before the label, e.g. to match how a list shows it. */
  icon?: ReactNode
  required?: boolean
  info?: ReactNode
  assistiveText?: ReactNode
}

/**
 * A checkbox field. The box sits before its label, and assistive text (or
 * the validation error) goes under the label.
 */
export function CheckboxField({
  field,
  label,
  icon,
  required = false,
  info,
  assistiveText
}: CheckboxFieldProps) {
  const id = useId()
  const descriptionId = `${id}-description`
  const error = fieldError(field)
  const description = error ?? assistiveText

  return (
    <div className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5">
      <input
        id={id}
        type="checkbox"
        name={field.name}
        className="mt-0.5 size-4 cursor-pointer accent-primary"
        checked={field.state.value}
        onBlur={field.handleBlur}
        onChange={(event) => field.handleChange(event.target.checked)}
        aria-describedby={description ? descriptionId : undefined}
        aria-invalid={error ? true : undefined}
        aria-required={required ? true : undefined}
      />
      <div className="flex items-center gap-1.5">
        <label
          htmlFor={id}
          className="flex cursor-pointer items-center gap-1.5 font-medium text-sm"
        >
          {icon ? <span className="[&_svg]:size-4">{icon}</span> : null}
          <span>
            {label}
            {required ? <RequiredMark /> : null}
          </span>
        </label>
        {info ? <InfoTooltip label={label}>{info}</InfoTooltip> : null}
      </div>
      {description ? (
        <p
          id={descriptionId}
          className={cn(
            'col-start-2 text-xs',
            error ? 'text-destructive' : 'text-muted-foreground'
          )}
        >
          {description}
        </p>
      ) : null}
    </div>
  )
}
