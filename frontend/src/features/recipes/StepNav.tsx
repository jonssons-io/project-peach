import { TriangleAlertIcon } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { cn } from '@/lib/utils'
import type { RecipeStep } from './steps'

/**
 * The recipe form's steps as a bar each (#356). Every step can be opened at
 * any time. After a save that didn't go through, the steps that miss
 * something are yellow with a warning sign. In a narrow pane only the
 * current step's name is written out.
 */
export function StepNav({
  steps,
  current,
  incomplete,
  onGo
}: {
  steps: readonly RecipeStep[]
  current: RecipeStep
  incomplete: RecipeStep[]
  onGo: (step: RecipeStep) => void
}) {
  const { t } = useTranslation()
  const currentIndex = steps.indexOf(current)
  return (
    <nav
      aria-label={t('recipes.form.steps.label')}
      className="@container shrink-0 px-4 pt-2"
    >
      <ol className="flex gap-1.5">
        {steps.map((step, index) => {
          const flagged = incomplete.includes(step)
          return (
            <li
              key={step}
              className="min-w-0 flex-1"
            >
              <button
                type="button"
                aria-current={step === current ? 'step' : undefined}
                onClick={() => onGo(step)}
                className={cn(
                  'grid min-h-9 w-full cursor-pointer content-start gap-1.5 rounded-sm pt-2 text-left text-xs outline-none hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50',
                  step === current
                    ? 'font-semibold text-foreground'
                    : 'text-muted-foreground'
                )}
              >
                <span
                  aria-hidden
                  className={cn(
                    'h-1 rounded-full',
                    flagged
                      ? 'bg-amber-500'
                      : index <= currentIndex
                        ? 'bg-primary'
                        : 'bg-border'
                  )}
                />
                <span className="flex min-w-0 items-center gap-1">
                  {flagged ? (
                    <TriangleAlertIcon
                      aria-hidden
                      className="size-3.5 shrink-0 text-amber-700 dark:text-amber-300"
                    />
                  ) : null}
                  <span className="@max-md:sr-only truncate">
                    {t(`recipes.form.steps.${step}.name`)}
                  </span>
                  {flagged ? (
                    <span className="sr-only">
                      {t('recipes.form.steps.incomplete')}
                    </span>
                  ) : null}
                </span>
              </button>
            </li>
          )
        })}
      </ol>
      <p
        aria-hidden
        className="@md:hidden text-muted-foreground text-xs"
      >
        {t('recipes.form.steps.position', {
          step: currentIndex + 1,
          count: steps.length,
          name: t(`recipes.form.steps.${current}.name`)
        })}
      </p>
    </nav>
  )
}
