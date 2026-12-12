import { useForm, useStore } from '@tanstack/react-form'
import { useRef } from 'react'
import { CheckboxField } from '@/components/form/CheckboxField'
import { DateField } from '@/components/form/DateField'
import { Button } from '@/components/ui/button'
import {
  MAX_PLAN_DAYS,
  type Plan,
  type PlanPeriod,
  type StartPlanBody
} from './api'
import { addDays, formatDay, formatPeriod, isDay, periodLength } from './dates'
import { nextFirstDay, overlapOf } from './overlap'

/** Two weeks from `firstDay`, by default tomorrow, keeping later dinners. */
export function defaultPeriod(
  todayDay: string,
  firstDay = addDays(todayDay, 1)
): StartPlanBody {
  return {
    firstDay,
    lastDay: addDays(firstDay, 13),
    keepLaterDinners: true
  }
}

export function firstDayError(value: string, todayDay: string) {
  if (!isDay(value)) return 'Välj första dagen.'
  if (value < todayDay) {
    return `Välj idag (${formatDay(todayDay)}) eller en senare dag.`
  }
  return undefined
}

export function lastDayError(value: string, firstDay: string) {
  if (!isDay(value)) return 'Välj sista dagen.'
  if (!isDay(firstDay)) return undefined
  if (value < firstDay) return 'Välj samma dag som första dagen eller senare.'
  if (periodLength(firstDay, value) > MAX_PLAN_DAYS) {
    return `En plan kan vara högst ${MAX_PLAN_DAYS} dagar. Välj senast ${formatDay(addDays(firstDay, MAX_PLAN_DAYS - 1))}.`
  }
  return undefined
}

function lengthText(firstDay: string, lastDay: string) {
  if (!isDay(firstDay) || !isDay(lastDay) || lastDay < firstDay) {
    return 'Planen slutar efter middagen den dagen'
  }
  const days = periodLength(firstDay, lastDay)
  return `Planen blir ${days} ${days === 1 ? 'dag' : 'dagar'}`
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
      ? `Om ni bekräftar denna plan så kommer planering efter ${formatDay(period.lastDay)} att tas bort.`
      : undefined
  }
  const prefix =
    'Perioden överlappar med en bekräftad plan. Om ni bekräftar denna plan så kommer all tidigare planering'
  return removesLater
    ? `${prefix} från ${formatDay(period.firstDay)} att skrivas över, och planering efter ${formatDay(period.lastDay)} kommer att tas bort.`
    : `${prefix} ${formatPeriod(overwritten[0].date, overwritten[overwritten.length - 1].date)} att skrivas över.`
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
  onSubmit,
  onCancel,
  saveFailed = false
}: StartPlanFormProps) {
  const form = useForm({
    defaultValues:
      period ?? defaultPeriod(today, nextFirstDay(confirmed, today)),
    onSubmit: ({ value }) => onSubmit(value)
  })
  const values = useStore(form.store, (state) => state.values)
  // Moving the first day keeps the period's length, so the last day follows.
  const length = useRef(0)
  length.current =
    isDay(values.firstDay) &&
    isDay(values.lastDay) &&
    values.lastDay >= values.firstDay
      ? periodLength(values.firstDay, values.lastDay)
      : 0
  const overlap = overlapText(values, confirmed)
  // The confirmed dinners after the period, which can be kept or removed.
  const later = validPeriod(values) ? overlapOf(values, confirmed).later : []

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
              label="Första dagen"
              required
              min={today}
              assistiveText="Dagen för planens första middag"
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
              label="Sista dagen"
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
                label={`Behåll planerade middagar ${formatPeriod(later[0].date, later[later.length - 1].date)}`}
                assistiveText="Avmarkera för att ta bort dem när ni bekräftar"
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
      </div>

      <div className="grid shrink-0 gap-3 border-t p-4">
        {saveFailed ? (
          <p
            role="alert"
            className="text-destructive text-sm"
          >
            Det gick inte att ta fram ett förslag. Försök igen.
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
                Avbryt
              </Button>
              <Button
                type="submit"
                disabled={!canSubmit || isSubmitting}
              >
                {isSubmitting ? 'Föreslår…' : 'Föreslå plan'}
              </Button>
            </div>
          )}
        </form.Subscribe>
      </div>
    </form>
  )
}
