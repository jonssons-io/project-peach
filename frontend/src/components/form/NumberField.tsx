import type { AnyFieldApi } from '@tanstack/react-form'
import { cn } from '@/lib/utils'
import { Field, type FieldProps, fieldError } from './Field'

type NumberFieldProps = Omit<FieldProps, 'children' | 'error'> & {
  /** A TanStack Form field whose value is the number as text. */
  field: AnyFieldApi
  /** Shown inside the input, after the value, e.g. `min` or `%`. */
  unit?: string
  placeholder?: string
  /** `decimal` for amounts like 1,5; whole numbers by default. */
  inputMode?: 'numeric' | 'decimal'
}

/** A number input with an optional unit inside it. */
export function NumberField({
  field,
  unit,
  placeholder,
  inputMode = 'numeric',
  ...fieldProps
}: NumberFieldProps) {
  return (
    <Field
      {...fieldProps}
      error={fieldError(field)}
    >
      {(control) => (
        <div
          className={cn(
            'flex h-9 w-full min-w-0 items-center gap-2 rounded-md border border-input bg-transparent px-3 shadow-xs transition-[color,box-shadow] focus-within:border-ring focus-within:ring-[3px] focus-within:ring-ring/50 has-[[aria-invalid=true]]:border-destructive dark:bg-input/30',
            // A soft fill instead of a frame, so a list isn't a stack of boxes.
            fieldProps.inRow &&
              'gap-1.5 border-transparent bg-muted px-2 shadow-none dark:bg-muted'
          )}
          // Clicking the unit or the padding focuses the input.
          onPointerDown={(event) => {
            if (event.target instanceof HTMLInputElement) return
            event.preventDefault()
            event.currentTarget.querySelector('input')?.focus()
          }}
        >
          <input
            {...control}
            name={field.name}
            inputMode={inputMode}
            autoComplete="off"
            className="h-full min-w-0 flex-1 bg-transparent text-base outline-none placeholder:text-muted-foreground md:text-sm"
            placeholder={placeholder}
            value={field.state.value}
            onBlur={field.handleBlur}
            onChange={(event) => field.handleChange(event.target.value)}
          />
          {unit ? (
            <span className="shrink-0 text-muted-foreground text-sm">
              {unit}
            </span>
          ) : null}
        </div>
      )}
    </Field>
  )
}
