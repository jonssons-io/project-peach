import { useForm, useStore } from '@tanstack/react-form'
import { Trash2Icon } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { CheckboxGroupField } from '@/components/form/CheckboxGroupField'
import { NumberField } from '@/components/form/NumberField'
import { RadioGroupField } from '@/components/form/RadioGroupField'
import { SelectField } from '@/components/form/SelectField'
import { TextField } from '@/components/form/TextField'
import { Button } from '@/components/ui/button'
import { t } from '@/lib/i18n'
import { addDays } from './dates'
import { eventKindDescription, eventKindLabel, kindBlockedOn } from './events'
import {
  EVENT_KINDS,
  MAX_NOTE_LENGTH,
  type PlanEvent,
  type PlanEventInput,
  type PlanEventKind
} from './events-api'
import { FRIDGE_DAYS } from './leftovers'
import { weekdayPlural } from './slot-rules'

export const EVENT_LIMITS = {
  servings: {
    min: 1,
    max: 50
  },
  maxMinutes: {
    min: 1,
    max: 600
  }
} as const

type EventFormValues = {
  kind: PlanEventKind | ''
  servings: string
  maxMinutes: string
  tag: string
  /** Where leftovers come from. */
  source: 'day' | 'freezer' | ''
  /** The leftovers' cooking day, YYYY-MM-DD. */
  sourceDate: string
  /** The freezer meals the leftovers day eats. */
  mealIds: string[]
  note: string
}

function wholeNumberError(
  value: string,
  {
    min,
    max
  }: {
    min: number
    max: number
  },
  /** The message for an empty field. */
  missing: string
) {
  const text = value.trim()
  if (!text) return missing
  const number = Number(text)
  if (!Number.isInteger(number) || number < min || number > max) {
    return t('planForms.eventForm.wholeNumber', {
      min,
      max
    })
  }
  return undefined
}

export function toEventInput(
  date: string,
  values: EventFormValues
): PlanEventInput {
  const base = {
    date,
    note: values.note.trim() || null
  }
  switch (values.kind) {
    case 'moreServings':
      return {
        ...base,
        kind: values.kind,
        servings: Number(values.servings)
      }
    case 'limitedTime':
      return {
        ...base,
        kind: values.kind,
        maxMinutes: Number(values.maxMinutes)
      }
    case 'special':
      return {
        ...base,
        kind: values.kind,
        tag: values.tag
      }
    case 'needLeftovers':
      return {
        ...base,
        kind: values.kind,
        source:
          values.source === 'freezer'
            ? {
                from: 'freezer',
                mealIds: values.mealIds
              }
            : {
                from: 'day',
                date: values.sourceDate
              }
      }
    case 'noDinner':
    case 'noCooking':
      return {
        ...base,
        kind: values.kind
      }
    default:
      throw new Error('No kind chosen')
  }
}

export type EventFormProps = {
  /** YYYY-MM-DD */
  date: string
  /** The event to change. Leave out to add one. */
  event?: PlanEvent
  /** The household's events around the day, to see what it can take. */
  events: PlanEvent[]
  /**
   * Earlier days, from today on, that leftovers can come from, with a
   * label such as "Ons 16 dec · Köttfärssås".
   */
  sourceDays: {
    date: string
    label: string
  }[]
  /** Freezer meals that are free, or reserved by this event. */
  freezerMeals: {
    id: string
    label: string
    description?: string
  }[]
  /** The special tags used on the household's recipes. */
  tags: string[]
  /** Servings for a normal dinner, the starting point for more servings. */
  defaultServings: number
  /** The day's normal cooking time limit from the settings, if any. */
  normalMaxMinutes?: number | null
  onSubmit: (input: PlanEventInput) => Promise<void>
  onCancel: () => void
  /** Shows a remove button when editing. */
  onDelete?: () => void
  deleting?: boolean
  /** A message when saving or removing failed. */
  error?: string
}

/**
 * Adds or changes one event on a day, laid out for a DrawerShell: the
 * fields scroll and the buttons stay at the bottom.
 */
export function EventForm({
  date,
  event,
  events,
  sourceDays,
  freezerMeals,
  tags,
  defaultServings,
  normalMaxMinutes = null,
  onSubmit,
  onCancel,
  onDelete,
  deleting = false,
  error
}: EventFormProps) {
  const { t } = useTranslation()
  const dayBefore = addDays(date, -1)
  const canUseDayBefore = sourceDays.some((day) => day.date === dayBefore)
  const leftovers = event?.kind === 'needLeftovers' ? event.source : undefined
  const freezerBlocked =
    freezerMeals.length === 0
      ? t('planForms.eventForm.noFreeBoxes')
      : events.some(
            (e) =>
              e.date === date && e.id !== event?.id && e.kind === 'moreServings'
          )
        ? t('planForms.eventForm.freezerNotWithMoreServings')
        : undefined
  const form = useForm({
    defaultValues: {
      kind: event?.kind ?? '',
      servings: String(
        event?.kind === 'moreServings' ? event.servings : defaultServings + 2
      ),
      // The day's normal limit, to adjust up or down from.
      maxMinutes: String(
        event?.kind === 'limitedTime'
          ? event.maxMinutes
          : (normalMaxMinutes ?? 30)
      ),
      tag: event?.kind === 'special' ? event.tag : (tags[0] ?? ''),
      // The day before when it can be, as before sources could be picked.
      source: leftovers?.from ?? (canUseDayBefore ? 'day' : ''),
      sourceDate:
        leftovers?.from === 'day'
          ? leftovers.date
          : canUseDayBefore
            ? dayBefore
            : (sourceDays.at(-1)?.date ?? ''),
      mealIds: leftovers?.from === 'freezer' ? leftovers.mealIds : [],
      note: event?.note ?? ''
    } as EventFormValues,
    onSubmit: ({ value }) => onSubmit(toEventInput(date, value))
  })
  const kind = useStore(form.store, (state) => state.values.kind)
  const source = useStore(form.store, (state) => state.values.source)

  const options = EVENT_KINDS.map((value) => {
    const blocked =
      kindBlockedOn(value, date, events, event?.id) ??
      (value === 'special' && tags.length === 0
        ? t('planForms.eventForm.noSpecialTags')
        : undefined)
    return {
      value,
      label: eventKindLabel(value),
      description: blocked ?? eventKindDescription(value),
      disabled: blocked !== undefined && value !== event?.kind
    }
  })

  return (
    <form
      noValidate
      className="flex min-h-0 flex-1 flex-col"
      onSubmit={(e) => {
        e.preventDefault()
        void form.handleSubmit()
      }}
    >
      <div className="grid flex-1 content-start gap-6 overflow-y-auto p-4">
        <form.Field
          name="kind"
          listeners={{
            // A hidden field's error mustn't block saving another kind.
            onChange: () => {
              for (const name of [
                'servings',
                'maxMinutes',
                'tag',
                'source',
                'sourceDate',
                'mealIds'
              ] as const) {
                form.resetField(name)
              }
            }
          }}
          validators={{
            onSubmit: ({ value }) =>
              value ? undefined : t('planForms.eventForm.kindMissing')
          }}
        >
          {(field) => (
            <RadioGroupField
              field={field}
              label={t('planForms.eventForm.kindLabel')}
              required
              options={options}
            />
          )}
        </form.Field>

        {kind === 'moreServings' ? (
          <form.Field
            name="servings"
            validators={{
              onChange: ({ value }) =>
                wholeNumberError(
                  value,
                  EVENT_LIMITS.servings,
                  t('planForms.eventForm.servingsMissing')
                )
            }}
          >
            {(field) => (
              <NumberField
                field={field}
                label={t('planForms.eventForm.servingsLabel')}
                required
                unit={t('planForms.eventForm.servingsUnit')}
                assistiveText={t('planForms.eventForm.servingsHelp', {
                  servings: defaultServings
                })}
                className="max-w-40"
              />
            )}
          </form.Field>
        ) : null}

        {kind === 'limitedTime' ? (
          <form.Field
            name="maxMinutes"
            validators={{
              onChange: ({ value }) =>
                wholeNumberError(
                  value,
                  EVENT_LIMITS.maxMinutes,
                  t('planForms.eventForm.maxMinutesMissing')
                )
            }}
          >
            {(field) => (
              <NumberField
                field={field}
                label={t('planForms.eventForm.maxMinutesLabel')}
                required
                unit={t('planForms.eventForm.maxMinutesUnit')}
                assistiveText={
                  normalMaxMinutes === null
                    ? t('planForms.eventForm.maxMinutesHelpNoLimit')
                    : t('planForms.eventForm.maxMinutesHelpNormal', {
                        minutes: normalMaxMinutes,
                        weekdays: weekdayPlural(date)
                      })
                }
                info={t('planForms.eventForm.maxMinutesInfo')}
                className="max-w-40"
              />
            )}
          </form.Field>
        ) : null}

        {kind === 'needLeftovers' ? (
          <form.Field
            name="source"
            listeners={{
              onChange: () => {
                form.resetField('sourceDate')
                form.resetField('mealIds')
              }
            }}
            validators={{
              onSubmit: ({ value }) =>
                value ? undefined : t('planForms.eventForm.sourceMissing')
            }}
          >
            {(field) => (
              <RadioGroupField
                field={field}
                label={t('planForms.eventForm.sourceLabel')}
                required
                options={[
                  {
                    value: 'day',
                    label: t('planForms.eventForm.sourceDay'),
                    description:
                      sourceDays.length === 0
                        ? t('planForms.eventForm.sourceDayNone', {
                            days: FRIDGE_DAYS
                          })
                        : t('planForms.eventForm.sourceDayDescription'),
                    disabled:
                      sourceDays.length === 0 && leftovers?.from !== 'day'
                  },
                  {
                    value: 'freezer',
                    label: t('planForms.eventForm.sourceFreezer'),
                    description:
                      freezerBlocked ??
                      t('planForms.eventForm.sourceFreezerDescription'),
                    disabled:
                      freezerBlocked !== undefined &&
                      leftovers?.from !== 'freezer'
                  }
                ]}
              />
            )}
          </form.Field>
        ) : null}

        {kind === 'needLeftovers' && source === 'day' ? (
          <form.Field
            name="sourceDate"
            validators={{
              onChange: ({ value }) =>
                value ? undefined : t('planForms.eventForm.sourceDateMissing')
            }}
          >
            {(field) => (
              <SelectField
                field={field}
                label={t('planForms.eventForm.sourceDateLabel')}
                required
                assistiveText={t('planForms.eventForm.sourceDateHelp', {
                  days: FRIDGE_DAYS
                })}
                options={sourceDays.map((day) => ({
                  value: day.date,
                  label: day.label
                }))}
                className="max-w-80"
              />
            )}
          </form.Field>
        ) : null}

        {kind === 'needLeftovers' && source === 'freezer' ? (
          <form.Field
            name="mealIds"
            validators={{
              onChange: ({ value }) =>
                value.length > 0
                  ? undefined
                  : t('planForms.eventForm.mealsMissing'),
              onSubmit: ({ value }) =>
                value.length > 0
                  ? undefined
                  : t('planForms.eventForm.mealsMissing')
            }}
          >
            {(field) => (
              <CheckboxGroupField
                field={field}
                label={t('planForms.eventForm.mealsLabel')}
                required
                assistiveText={t('planForms.eventForm.mealsHelp')}
                options={freezerMeals.map((meal) => ({
                  value: meal.id,
                  label: meal.label,
                  description: meal.description
                }))}
              />
            )}
          </form.Field>
        ) : null}

        {kind === 'special' ? (
          <form.Field
            name="tag"
            validators={{
              onChange: ({ value }) =>
                value ? undefined : t('planForms.eventForm.tagMissing')
            }}
          >
            {(field) => (
              <SelectField
                field={field}
                label={t('planForms.eventForm.tagLabel')}
                required
                assistiveText={t('planForms.eventForm.tagHelp')}
                options={[
                  // A tag no recipe has any more stays pickable on its event.
                  ...(field.state.value && !tags.includes(field.state.value)
                    ? [
                        field.state.value
                      ]
                    : []),
                  ...tags
                ].map((tag) => ({
                  value: tag,
                  label: tag
                }))}
                className="max-w-64"
              />
            )}
          </form.Field>
        ) : null}

        <form.Field
          name="note"
          validators={{
            onChange: ({ value }) =>
              value.trim().length > MAX_NOTE_LENGTH
                ? t('planForms.eventForm.noteTooLong', {
                    max: MAX_NOTE_LENGTH
                  })
                : undefined
          }}
        >
          {(field) => (
            <TextField
              field={field}
              label={t('planForms.eventForm.noteLabel')}
              placeholder={t('planForms.eventForm.notePlaceholder')}
              assistiveText={t('planForms.eventForm.noteHelp', {
                max: MAX_NOTE_LENGTH
              })}
            />
          )}
        </form.Field>
      </div>

      <div className="grid shrink-0 gap-3 border-t p-4">
        {error ? (
          <p
            role="alert"
            className="text-destructive text-sm"
          >
            {error}
          </p>
        ) : null}
        <form.Subscribe
          selector={(state) => [
            state.canSubmit,
            state.isSubmitting
          ]}
        >
          {([canSubmit, isSubmitting]) => (
            <div className="flex flex-wrap items-center gap-2">
              {event && onDelete ? (
                <Button
                  variant="ghost"
                  className="text-destructive hover:text-destructive"
                  disabled={deleting || isSubmitting}
                  onClick={onDelete}
                >
                  <Trash2Icon />
                  {deleting
                    ? t('planForms.eventForm.removing')
                    : t('common.remove')}
                </Button>
              ) : null}
              <div className="ml-auto flex gap-2">
                <Button
                  variant="outline"
                  onClick={onCancel}
                >
                  {t('common.cancel')}
                </Button>
                <Button
                  type="submit"
                  disabled={!canSubmit || isSubmitting || deleting}
                >
                  {isSubmitting
                    ? t('common.saving')
                    : event
                      ? t('common.save')
                      : t('common.add')}
                </Button>
              </div>
            </div>
          )}
        </form.Subscribe>
      </div>
    </form>
  )
}
