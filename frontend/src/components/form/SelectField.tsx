import type { AnyFieldApi } from '@tanstack/react-form'
import { Field, type FieldProps, fieldError } from './Field'

type SelectFieldProps = Omit<FieldProps, 'children' | 'error'> & {
  field: AnyFieldApi
  options: readonly {
    value: string
    label: string
  }[]
}

/** A native select, so phones show their own picker. */
export function SelectField({
  field,
  options,
  ...fieldProps
}: SelectFieldProps) {
  return (
    <Field
      {...fieldProps}
      error={fieldError(field)}
    >
      {(control) => (
        <select
          {...control}
          name={field.name}
          className="h-9 w-full min-w-0 cursor-pointer rounded-md border border-input bg-transparent px-3 text-base shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-invalid:border-destructive md:text-sm dark:bg-input/30"
          value={field.state.value}
          onBlur={field.handleBlur}
          onChange={(event) => field.handleChange(event.target.value)}
        >
          {options.map((option) => (
            <option
              key={option.value}
              value={option.value}
            >
              {option.label}
            </option>
          ))}
        </select>
      )}
    </Field>
  )
}
