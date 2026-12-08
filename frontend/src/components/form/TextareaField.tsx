import type { AnyFieldApi } from '@tanstack/react-form'
import { Field, type FieldProps, fieldError } from './Field'

type TextareaFieldProps = Omit<FieldProps, 'children' | 'error'> & {
  /** A TanStack Form field with a string value. */
  field: AnyFieldApi
  placeholder?: string
  rows?: number
}

/** A multi-line text input that keeps line breaks. */
export function TextareaField({
  field,
  placeholder,
  rows = 5,
  ...fieldProps
}: TextareaFieldProps) {
  return (
    <Field
      {...fieldProps}
      error={fieldError(field)}
    >
      {(control) => (
        <textarea
          {...control}
          name={field.name}
          rows={rows}
          placeholder={placeholder}
          className="w-full min-w-0 resize-y rounded-md border border-input bg-transparent px-3 py-2 text-base shadow-xs outline-none transition-[color,box-shadow] placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-invalid:border-destructive md:text-sm dark:bg-input/30"
          value={field.state.value}
          onBlur={field.handleBlur}
          onChange={(event) => field.handleChange(event.target.value)}
        />
      )}
    </Field>
  )
}
