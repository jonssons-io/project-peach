import type { AnyFieldApi } from '@tanstack/react-form'
import { InfoIcon } from 'lucide-react'
import { type ReactNode, useId, useState } from 'react'
import { useTranslation } from 'react-i18next'
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger
} from '@/components/ui/tooltip'
import { cn } from '@/lib/utils'

/** Props a field hands to its control so it's labelled and described. */
export type ControlProps = {
  id: string
  'aria-describedby'?: string
  'aria-invalid'?: true
  'aria-required'?: true
}

export type FieldProps = {
  label: string
  /** Shows a red `*` right after the label. */
  required?: boolean
  /** Extra explanation behind an info icon next to the label. */
  info?: ReactNode
  /** Help under the control. A validation error replaces it. */
  assistiveText?: ReactNode
  error?: string
  /**
   * For a field in a row of a list: the control is a cell in the row's grid,
   * the label is only read out, and the help or error gets a line of its own
   * under the row. The row must be a `relative` grid.
   */
  inRow?: boolean
  className?: string
  children: (control: ControlProps) => ReactNode
}

/**
 * One form field:
 *
 *   label* (i)
 *   control
 *   assistive text, or the validation error
 *
 * Where help text goes (assistive text, tooltip, section description) is
 * a frontend-wide rule in frontend/CLAUDE.md.
 */
export function Field({
  label,
  required = false,
  info,
  assistiveText,
  error,
  inRow = false,
  className,
  children
}: FieldProps) {
  const id = useId()
  const descriptionId = `${id}-description`
  const description = error ?? assistiveText

  return (
    <div
      className={cn(
        inRow ? 'contents' : 'grid content-start gap-1.5',
        className
      )}
    >
      <div className={inRow ? 'sr-only' : 'flex items-center gap-1.5'}>
        <label
          htmlFor={id}
          className="font-medium text-sm"
        >
          {label}
          {required ? <RequiredMark /> : null}
        </label>
        {info ? <InfoTooltip label={label}>{info}</InfoTooltip> : null}
      </div>
      {children({
        id,
        'aria-describedby': description ? descriptionId : undefined,
        'aria-invalid': error ? true : undefined,
        'aria-required': required ? true : undefined
      })}
      {description ? (
        <p
          id={descriptionId}
          className={cn(
            'text-xs',
            inRow && 'order-1 col-span-full',
            error ? 'text-destructive' : 'text-muted-foreground'
          )}
        >
          {description}
        </p>
      ) : null}
    </div>
  )
}

export function RequiredMark() {
  return (
    <span
      aria-hidden="true"
      className="text-destructive"
    >
      *
    </span>
  )
}

/**
 * An info icon whose tooltip opens on hover and focus, and on tap for
 * touch screens.
 */
export function InfoTooltip({
  label,
  children
}: {
  label: string
  children: ReactNode
}) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  return (
    <Tooltip
      open={open}
      onOpenChange={setOpen}
    >
      <TooltipTrigger
        type="button"
        aria-label={t('form.moreAbout', {
          label
        })}
        className="flex cursor-pointer rounded-full text-muted-foreground outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50 [&_svg]:size-4"
        onClick={(event) => {
          event.preventDefault()
          setOpen((wasOpen) => !wasOpen)
        }}
      >
        <InfoIcon />
      </TooltipTrigger>
      <TooltipContent>{children}</TooltipContent>
    </Tooltip>
  )
}

/** The field's first error, once the user has touched it or tried to save. */
export function fieldError(field: AnyFieldApi): string | undefined {
  if (!field.state.meta.isTouched) return undefined
  const error = field.state.meta.errors.find(Boolean)
  return error ? String(error) : undefined
}
