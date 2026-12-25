import type { AnyFieldApi } from '@tanstack/react-form'
import { type ReactNode, useId } from 'react'
import { useTranslation } from 'react-i18next'
import { ButtonGroup } from '@/components/ui/button-group'
import { InfoTooltip } from './Field'

type YesNoFieldProps = {
  /** A TanStack Form field with a boolean value. */
  field: AnyFieldApi
  label: string
  /** A small icon before the label, e.g. to match how a list shows it. */
  icon?: ReactNode
  info?: ReactNode
  assistiveText?: ReactNode
}

/**
 * A yes/no question answered with Nej or Ja side by side, so the answer is
 * readable without knowing what an empty checkbox means.
 */
export function YesNoField({
  field,
  label,
  icon,
  info,
  assistiveText
}: YesNoFieldProps) {
  const { t } = useTranslation()
  const id = useId()
  return (
    <div className="flex items-center justify-between gap-4">
      <div className="grid min-w-0 gap-0.5">
        <div className="flex items-center gap-1.5">
          <span
            id={`${id}-label`}
            className="flex items-center gap-1.5 font-medium text-sm"
          >
            {icon ? <span className="[&_svg]:size-4">{icon}</span> : null}
            {label}
          </span>
          {info ? <InfoTooltip label={label}>{info}</InfoTooltip> : null}
        </div>
        {assistiveText ? (
          <p
            id={`${id}-description`}
            className="text-muted-foreground text-xs"
          >
            {assistiveText}
          </p>
        ) : null}
      </div>
      <ButtonGroup
        labelledBy={`${id}-label`}
        describedBy={assistiveText ? `${id}-description` : undefined}
        value={field.state.value ? 'yes' : 'no'}
        options={[
          {
            value: 'no',
            label: t('common.no')
          },
          {
            value: 'yes',
            label: t('common.yes')
          }
        ]}
        onBlur={field.handleBlur}
        onChange={(value) => field.handleChange(value === 'yes')}
      />
    </div>
  )
}
