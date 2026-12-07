import type { AnyFieldApi } from '@tanstack/react-form'
import { Input } from '@/components/ui/input'
import { Field, type FieldProps, fieldError } from './Field'

type TextFieldProps = Omit<FieldProps, 'children' | 'error'> & {
  /** A TanStack Form field with a string value. */
  field: AnyFieldApi
  placeholder?: string
  autoComplete?: string
  /** The input type, for the keyboard and autofill on phones. */
  type?: 'text' | 'email'
}

/** A single-line text input. */
export function TextField({
  field,
  placeholder,
  autoComplete = 'off',
  type = 'text',
  ...fieldProps
}: TextFieldProps) {
  return (
    <Field
      {...fieldProps}
      error={fieldError(field)}
    >
      {(control) => (
        <Input
          {...control}
          name={field.name}
          type={type}
          autoComplete={autoComplete}
          placeholder={placeholder}
          value={field.state.value}
          onBlur={field.handleBlur}
          onChange={(event) => field.handleChange(event.target.value)}
        />
      )}
    </Field>
  )
}
