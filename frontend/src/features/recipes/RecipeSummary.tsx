import { useTranslation } from 'react-i18next'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'
import type { RecipeStep } from './steps'

/** A step's row in the summary: what is filled in, one text per line. */
export type SummaryRow = {
  step: RecipeStep
  texts: string[]
}

/** What the recipe form holds, step by step, each with a way back to it. */
export function RecipeSummary({
  rows,
  incomplete,
  onChange
}: {
  rows: SummaryRow[]
  /** The steps that stopped the last save. */
  incomplete: RecipeStep[]
  onChange: (step: RecipeStep) => void
}) {
  const { t } = useTranslation()
  return (
    <ul className="divide-y overflow-hidden rounded-lg border">
      {rows.map(({ step, texts }) => {
        const name = t(`recipes.form.steps.${step}.name`)
        return (
          <li
            key={step}
            className={cn(
              'flex items-start justify-between gap-3 py-2 pr-2 pl-4',
              incomplete.includes(step) && 'bg-amber-500/10'
            )}
          >
            <div className="grid min-w-0 gap-0.5 py-1.5 text-sm">
              <span className="text-muted-foreground text-xs">{name}</span>
              {texts.length > 0 ? (
                texts.map((text) => (
                  <span
                    key={text}
                    className="break-words"
                  >
                    {text}
                  </span>
                ))
              ) : (
                <span className="text-muted-foreground">
                  {t('recipes.form.summary.empty')}
                </span>
              )}
            </div>
            <Button
              variant="ghost"
              size="sm"
              aria-label={t('recipes.form.summary.changeStep', {
                step: name
              })}
              onClick={() => onChange(step)}
            >
              {t('recipes.form.summary.change')}
            </Button>
          </li>
        )
      })}
    </ul>
  )
}
