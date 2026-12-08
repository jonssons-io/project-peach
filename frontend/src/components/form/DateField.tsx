import type { AnyFieldApi } from '@tanstack/react-form'
import { Input } from '@/components/ui/input'
import { Field, type FieldProps, fieldError } from './Field'

type DateFieldProps = Omit<FieldProps, 'children' | 'error'> & {
  /** A TanStack Form field whose value is a day as `YYYY-MM-DD`, or ''. */
  field: AnyFieldApi
  /** The earliest day the picker offers, as `YYYY-MM-DD`. */
  min?: string
  /** The latest day the picker offers, as `YYYY-MM-DD`. */
  max?: string
}

/** A day, picked with the browser's own date picker. */
export function DateField({ field, min, max, ...fieldProps }: DateFieldProps) {
  return (
    <Field
      {...fieldProps}
      error={fieldError(field)}
    >
      {(control) => (
        <Input
          {...control}
          name={field.name}
          type="date"
          min={min}
          max={max}
          value={field.state.value}
          onBlur={field.handleBlur}
          onChange={(event) => field.handleChange(event.target.value)}
        />
      )}
    </Field>
  )
}
