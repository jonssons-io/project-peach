import { useForm, useStore } from '@tanstack/react-form'
import { useRef } from 'react'
import { useTranslation } from 'react-i18next'
import { CheckboxField } from '@/components/form/CheckboxField'
import { DateField } from '@/components/form/DateField'
import { Button } from '@/components/ui/button'
import { t } from '@/lib/i18n'
import {
  MAX_PLAN_DAYS,
  type Plan,
  type PlanDay,
  type PlanLengthSuggestion,
  type PlanPeriod,
  type StartPlanBody
} from './api'
import { addDays, formatDay, formatPeriod, isDay, periodLength } from './dates'
import { handAddedIn, nextFirstDay, overlapOf } from './overlap'

/** A new plan's length when the freezer has no suggestion to use. */
export const DEFAULT_PLAN_DAYS = 14

/**
 * The shortest suggestion the period is prefilled with (#75). The freezer
 * may cover only a few dinners, and a plan that short is rarely wanted, so
 * a shorter suggestion is shown and offered but not filled in.
 */
export const MIN_PREFILLED_DAYS = 7

/** How long a new plan is to begin with, given the freezer's suggestion. */
export function prefilledDays(
  suggestion: PlanLengthSuggestion | null | undefined
): number {
  const days = suggestion?.days ?? null
  return days !== null && days >= MIN_PREFILLED_DAYS ? days : DEFAULT_PLAN_DAYS
}

/**
 * `days` days from `firstDay`: by default two weeks from tomorrow, keeping
 * later dinners.
 */
export function defaultPeriod(
  todayDay: string,
  firstDay = addDays(todayDay, 1),
  days = DEFAULT_PLAN_DAYS
): StartPlanBody {
  return {
    firstDay,
    lastDay: addDays(firstDay, days - 1),
    keepLaterDinners: true
  }
}

export function firstDayError(value: string, todayDay: string) {
  if (!isDay(value)) return t('planForms.startPlanForm.firstDayMissing')
  if (value < todayDay) {
    return t('planForms.startPlanForm.firstDayTooEarly', {
      today: formatDay(todayDay)
    })
  }
  return undefined
}

export function lastDayError(value: string, firstDay: string) {
  if (!isDay(value)) return t('planForms.startPlanForm.lastDayMissing')
  if (!isDay(firstDay)) return undefined
  if (value < firstDay) return t('planForms.startPlanForm.lastDayBeforeFirst')
  if (periodLength(firstDay, value) > MAX_PLAN_DAYS) {
    return t('planForms.startPlanForm.lastDayTooLate', {
      max: MAX_PLAN_DAYS,
      day: formatDay(addDays(firstDay, MAX_PLAN_DAYS - 1))
    })
  }
  return undefined
}

function lengthText(firstDay: string, lastDay: string) {
  if (!isDay(firstDay) || !isDay(lastDay) || lastDay < firstDay) {
    return t('planForms.startPlanForm.lengthUnknown')
  }
  return t('planForms.startPlanForm.length', {
    count: periodLength(firstDay, lastDay)
  })
}

/** Whether a period's two days are set and in order. */
function validPeriod(period: PlanPeriod) {
  return (
    isDay(period.firstDay) &&
    isDay(period.lastDay) &&
    period.firstDay <= period.lastDay
  )
}

/**
 * What confirming the period will do to the confirmed plan's dinners (#85),
 * or undefined when it replaces and removes none.
 */
export function overlapText(
  period: StartPlanBody,
  confirmed: Plan | null
): string | undefined {
  if (!validPeriod(period)) return undefined
  const { overwritten, later } = overlapOf(period, confirmed)
  const removesLater = !period.keepLaterDinners && later.length > 0
  if (overwritten.length === 0) {
    return removesLater
      ? t('planForms.startPlanForm.removesLater', {
          lastDay: formatDay(period.lastDay)
        })
      : undefined
  }
  return removesLater
    ? t('planForms.startPlanForm.overwritesAndRemovesLater', {
        firstDay: formatDay(period.firstDay),
        lastDay: formatDay(period.lastDay)
      })
    : t('planForms.startPlanForm.overwrites', {
        period: formatPeriod(
          overwritten[0].date,
          overwritten[overwritten.length - 1].date
        )
      })
}

export type StartPlanFormProps = {
  /** Today as YYYY-MM-DD, the earliest first day. */
  today: string
  /** The draft's period, when changing it. */
  period?: StartPlanBody
  /**
   * The confirmed plan, to start after it by default and to say what an
   * overlapping period does to it (#85).
   */
  confirmed?: Plan | null
  /**
   * The planned days the calendar lists ahead (#136): the dinners added by
   * hand inside the period are replaced when the plan is confirmed.
   */
  planned?: PlanDay[]
  /**
   * How many dinners the freezer covers (#75). A new plan starts at its
   * length when that's a week or more, and it's shown either way.
   */
  suggestion?: PlanLengthSuggestion | null
  onSubmit: (period: StartPlanBody) => Promise<void>
  onCancel: () => void
  saveFailed?: boolean
}

/**
 * The start-plan flow's fields, laid out for a DrawerShell: the fields
 * scroll and the buttons stay at the bottom.
 */
export function StartPlanForm({
  today,
  period,
  confirmed = null,
  planned = [],
  suggestion = null,
  onSubmit,
  onCancel,
  saveFailed = false
}: StartPlanFormProps) {
  const { t } = useTranslation()
  const form = useForm({
    defaultValues: {
      // Dinners added by hand stay unless the household says otherwise.
      keepHandAddedDinners: true,
      ...(period ??
        defaultPeriod(
          today,
          nextFirstDay(confirmed, today),
          prefilledDays(suggestion)
        ))
    },
    onSubmit: ({ value }) => {
      // The choice is only asked, and sent, when dinners added by hand are
      // inside the period (#136).
      const { keepHandAddedDinners, ...rest } = value
      return onSubmit(
        handAddedNow.current.length > 0
          ? {
              ...rest,
              keepHandAddedDinners: keepHandAddedDinners ?? true
            }
          : rest
      )
    }
  })
  const values = useStore(form.store, (state) => state.values)
  const handAddedNow = useRef<PlanDay[]>([])
  // Moving the first day keeps the period's length, so the last day follows.
  const length = useRef(0)
  length.current =
    isDay(values.firstDay) &&
    isDay(values.lastDay) &&
    values.lastDay >= values.firstDay
      ? periodLength(values.firstDay, values.lastDay)
      : 0
  const suggestedDays = suggestion?.days ?? null
  const overlap = overlapText(values, confirmed)
  // The confirmed dinners after the period, which can be kept or removed.
  const later = validPeriod(values) ? overlapOf(values, confirmed).later : []
  const handAdded = validPeriod(values)
    ? handAddedIn(planned, values, confirmed, today)
    : []
  handAddedNow.current = handAdded
  const keepHandAdded = values.keepHandAddedDinners ?? true

  return (
    <form
      noValidate
      className="flex min-h-0 flex-1 flex-col"
      onSubmit={(event) => {
        event.preventDefault()
        void form.handleSubmit()
      }}
    >
      <div className="grid flex-1 content-start gap-6 overflow-y-auto p-4">
        {suggestion && suggestion.freezerDinners > 0 ? (
          <div className="grid gap-2 rounded-lg border bg-muted/40 p-3 text-sm">
            <p className="font-medium">
              {t('planForms.startPlanForm.freezerCovers', {
                count: suggestion.freezerDinners
              })}
            </p>
            <p className="text-muted-foreground">
              {t('planForms.startPlanForm.freezerCoversHelp')}
            </p>
            {suggestedDays !== null &&
            isDay(values.firstDay) &&
            length.current !== suggestedDays ? (
              <Button
                variant="outline"
                size="sm"
                className="justify-self-start"
                onClick={() =>
                  form.setFieldValue(
                    'lastDay',
                    addDays(values.firstDay, suggestedDays - 1)
                  )
                }
              >
                {t('planForms.startPlanForm.useSuggestion', {
                  count: suggestedDays
                })}
              </Button>
            ) : null}
          </div>
        ) : null}

        <form.Field
          name="firstDay"
          listeners={{
            onChange: ({ value }) => {
              if (isDay(value) && length.current > 0) {
                form.setFieldValue(
                  'lastDay',
                  addDays(value, length.current - 1)
                )
              }
            }
          }}
          validators={{
            onChange: ({ value }) => firstDayError(value, today)
          }}
        >
          {(field) => (
            <DateField
              field={field}
              label={t('planForms.startPlanForm.firstDayLabel')}
              required
              min={today}
              assistiveText={t('planForms.startPlanForm.firstDayHelp')}
              className="max-w-56"
            />
          )}
        </form.Field>

        <form.Field
          name="lastDay"
          validators={{
            onChangeListenTo: [
              'firstDay'
            ],
            onChange: ({ value, fieldApi }) =>
              lastDayError(value, fieldApi.form.getFieldValue('firstDay'))
          }}
        >
          {(field) => (
            <DateField
              field={field}
              label={t('planForms.startPlanForm.lastDayLabel')}
              required
              min={isDay(values.firstDay) ? values.firstDay : today}
              assistiveText={lengthText(values.firstDay, values.lastDay)}
              className="max-w-56"
            />
          )}
        </form.Field>

        {later.length > 0 ? (
          <form.Field name="keepLaterDinners">
            {(field) => (
              <CheckboxField
                field={field}
                label={t('planForms.startPlanForm.keepLater', {
                  period: formatPeriod(
                    later[0].date,
                    later[later.length - 1].date
                  )
                })}
                assistiveText={t('planForms.startPlanForm.keepLaterHelp')}
              />
            )}
          </form.Field>
        ) : null}

        {overlap ? (
          <p
            role="status"
            className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-amber-900 text-sm dark:text-amber-200"
          >
            {overlap}
          </p>
        ) : null}
        {handAdded.length > 0 ? (
          <form.Field name="keepHandAddedDinners">
            {(field) => (
              <CheckboxField
                field={field}
                label={t('planForms.startPlanForm.keepHandAdded', {
                  count: handAdded.length
                })}
                assistiveText={t('planForms.startPlanForm.keepHandAddedHelp')}
              />
            )}
          </form.Field>
        ) : null}
        {handAdded.length > 0 && !keepHandAdded ? (
          <p
            role="status"
            className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-amber-900 text-sm dark:text-amber-200"
          >
            {t('planForms.startPlanForm.replacesHandAdded', {
              count: handAdded.length
            })}
          </p>
        ) : null}
      </div>

      <div className="grid shrink-0 gap-3 border-t p-4">
        {saveFailed ? (
          <p
            role="alert"
            className="text-destructive text-sm"
          >
            {t('planForms.startPlanForm.saveFailed')}
          </p>
        ) : null}
        <form.Subscribe
          selector={(state) => [
            state.canSubmit,
            state.isSubmitting
          ]}
        >
          {([canSubmit, isSubmitting]) => (
            <div className="flex justify-end gap-2">
              <Button
                variant="outline"
                onClick={onCancel}
              >
                {t('common.cancel')}
              </Button>
              <Button
                type="submit"
                disabled={!canSubmit || isSubmitting}
              >
                {isSubmitting
                  ? t('planForms.startPlanForm.submitting')
                  : t('planForms.startPlanForm.submit')}
              </Button>
            </div>
          )}
        </form.Subscribe>
      </div>
    </form>
  )
}
