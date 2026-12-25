import { useOrganization, useUser } from '@clerk/react'
import { useForm } from '@tanstack/react-form'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CalendarPlusIcon } from 'lucide-react'
import { type ReactNode, useId } from 'react'
import { useTranslation } from 'react-i18next'
import { isNetworkFailure } from '@/api/problem'
import { DrawerShell } from '@/components/drawer/DrawerShell'
import { CheckboxField } from '@/components/form/CheckboxField'
import { NumberField } from '@/components/form/NumberField'
import { SelectField } from '@/components/form/SelectField'
import { SwatchField } from '@/components/form/SwatchField'
import { Button } from '@/components/ui/button'
import {
  type CalendarAccess,
  useCalendarAccess,
  withBackendVerdict
} from '@/features/calendar/access'
import {
  calendarProblemAction,
  calendarsQueryOptions,
  DEFAULT_EVENT_COLOR,
  type DinnerCalendar,
  EVENT_COLORS,
  eventColorName,
  type GoogleCalendar,
  isCalendarAccessMissing,
  isCalendarNotWritable,
  isEventColorId
} from '@/features/calendar/api'
import { t } from '@/lib/i18n'
import {
  type HouseholdSettings,
  LIMITS,
  saveSettings,
  settingsQueryKey,
  settingsQueryOptions,
  WEEKDAYS,
  type Weekday,
  weekdayLabel
} from './settings'

const colorOptions = () =>
  EVENT_COLORS.map((color) => ({
    value: color.id,
    label: eventColorName(color.id),
    color: color.hex
  }))

const weekdayOptions = () =>
  WEEKDAYS.map((day) => ({
    value: day,
    label: weekdayLabel(day)
  }))

type SettingsDrawerProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
}

/** The household's planner settings, opened from the profile menu. */
export function SettingsDrawer({ open, onOpenChange }: SettingsDrawerProps) {
  const { t } = useTranslation()
  return (
    <DrawerShell
      open={open}
      onOpenChange={onOpenChange}
      title={t('settings.title')}
      description={t('settings.description')}
    >
      {open ? <SettingsPanel onDone={() => onOpenChange(false)} /> : null}
    </DrawerShell>
  )
}

function SettingsPanel({ onDone }: { onDone: () => void }) {
  const { organization } = useOrganization()
  const householdId = organization?.id

  if (!householdId) return <Loading />

  return (
    <LoadedSettings
      householdId={householdId}
      onDone={onDone}
    />
  )
}

function Loading() {
  const { t } = useTranslation()
  return (
    <p className="p-4 text-muted-foreground text-sm">{t('common.loading')}</p>
  )
}

function LoadedSettings({
  householdId,
  onDone
}: {
  householdId: string
  onDone: () => void
}) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const settings = useQuery(settingsQueryOptions(householdId))
  const save = useMutation({
    mutationFn: saveSettings,
    onSuccess: (saved) => {
      queryClient.setQueryData(settingsQueryKey(householdId), saved)
      onDone()
    }
  })
  const calendar = useCalendarContext(save.error)

  if (settings.isPending) return <Loading />

  if (settings.isError) {
    return (
      <div
        role="alert"
        className="grid justify-items-start gap-3 p-4 text-sm"
      >
        <p>{t('settings.loadFailed')}</p>
        <Button
          variant="outline"
          onClick={() => settings.refetch()}
        >
          {t('common.retry')}
        </Button>
      </div>
    )
  }

  return (
    <SettingsForm
      initial={settings.data}
      onSubmit={(values) => save.mutateAsync(values).then(() => undefined)}
      onCancel={onDone}
      saveFailed={save.isError}
      offline={isNetworkFailure(save.error)}
      saveProblem={
        isCalendarAccessMissing(save.error)
          ? 'calendarAccessMissing'
          : isCalendarNotWritable(save.error)
            ? 'calendarNotWritable'
            : undefined
      }
      calendar={calendar}
    />
  )
}

/** What the calendar section needs beyond the form's own values. */
export type CalendarContext = {
  access: CalendarAccess
  /** The member's writable calendars; `undefined` until loaded or granted. */
  calendars: GoogleCalendar[] | undefined
  calendarsFailed: boolean
  currentUserId: string
  /** A member's display name, from the household's members. */
  memberName: (userId: string) => string | undefined
}

/**
 * `saveError` is the last failed save: a 422 `calendarAccessMissing` there
 * means the backend sees no calendar access, like on the calendar list.
 */
function useCalendarContext(saveError?: unknown): CalendarContext {
  const queryClient = useQueryClient()
  const { user } = useUser()
  const { memberships } = useOrganization({
    memberships: {
      pageSize: 50
    }
  })
  const access = useCalendarAccess(() => {
    void queryClient.invalidateQueries({
      queryKey: calendarsQueryOptions().queryKey
    })
  })
  const calendars = useQuery({
    ...calendarsQueryOptions(),
    enabled: access.granted
  })

  return {
    access: withBackendVerdict(access, calendars.error, saveError),
    calendars: calendars.data,
    calendarsFailed: calendars.isError,
    currentUserId: user?.id ?? '',
    memberName: (userId) => {
      const person = memberships?.data?.find(
        (membership) => membership.publicUserData?.userId === userId
      )?.publicUserData
      if (!person) return undefined
      return (
        [
          person.firstName,
          person.lastName
        ]
          .filter(Boolean)
          .join(' ') || person.identifier
      )
    }
  }
}

// --- The form ---------------------------------------------------------------

/** Numbers are edited as text so an empty field is possible. */
type SettingsFormValues = Omit<
  HouseholdSettings,
  | 'dinnerCalendar'
  | 'maxCookingMinutes'
  | 'proteinGapDays'
  | 'proteinFamilyGapDays'
  | 'recipeGapDays'
  | 'favouriteRecipeGapDays'
  | 'packTolerancePercent'
  | 'defaultServings'
> & {
  maxCookingMinutes: Record<Weekday, string>
  proteinGapDays: string
  proteinFamilyGapDays: string
  recipeGapDays: string
  favouriteRecipeGapDays: string
  packTolerancePercent: string
  defaultServings: string
  /** `''` means no sync. */
  calendarId: string
  calendarColorId: string
}

function toFormValues({
  dinnerCalendar,
  ...settings
}: HouseholdSettings): SettingsFormValues {
  return {
    ...settings,
    calendarId: dinnerCalendar?.calendarId ?? '',
    calendarColorId: dinnerCalendar?.colorId ?? DEFAULT_EVENT_COLOR,
    maxCookingMinutes: Object.fromEntries(
      WEEKDAYS.map((day) => [
        day,
        settings.maxCookingMinutes[day]?.toString() ?? ''
      ])
    ) as Record<Weekday, string>,
    proteinGapDays: String(settings.proteinGapDays),
    proteinFamilyGapDays: String(settings.proteinFamilyGapDays),
    recipeGapDays: String(settings.recipeGapDays),
    favouriteRecipeGapDays: String(settings.favouriteRecipeGapDays),
    packTolerancePercent: String(settings.packTolerancePercent),
    defaultServings: String(settings.defaultServings)
  }
}

/**
 * The dinner calendar to save. Keeping the same calendar keeps who connected
 * it; a new one is written with the saving member's Google account.
 */
function toDinnerCalendar(
  { calendarId, calendarColorId }: SettingsFormValues,
  initial: DinnerCalendar | null,
  calendar: CalendarContext | undefined
): DinnerCalendar | null {
  if (calendarId === '') return null
  const colorId = isEventColorId(calendarColorId)
    ? calendarColorId
    : DEFAULT_EVENT_COLOR
  if (initial && calendarId === initial.calendarId) {
    return {
      ...initial,
      colorId
    }
  }
  return {
    calendarId,
    calendarName:
      calendar?.calendars?.find((option) => option.id === calendarId)?.name ??
      calendarId,
    colorId,
    connectedByUserId: calendar?.currentUserId ?? '',
    problem: null
  }
}

function fromFormValues(
  { calendarId: _id, calendarColorId: _color, ...values }: SettingsFormValues,
  dinnerCalendar: DinnerCalendar | null
): HouseholdSettings {
  return {
    ...values,
    dinnerCalendar,
    maxCookingMinutes: Object.fromEntries(
      WEEKDAYS.map((day) => {
        const text = values.maxCookingMinutes[day].trim()
        return [
          day,
          text === '' ? null : Number(text)
        ]
      })
    ) as Record<Weekday, number | null>,
    proteinGapDays: Number(values.proteinGapDays),
    proteinFamilyGapDays: Number(values.proteinFamilyGapDays),
    recipeGapDays: Number(values.recipeGapDays),
    favouriteRecipeGapDays: Number(values.favouriteRecipeGapDays),
    packTolerancePercent: Number(values.packTolerancePercent),
    defaultServings: Number(values.defaultServings)
  }
}

/**
 * An error message if `text` isn't a whole number within the range, or is
 * empty when a value is required.
 */
export function wholeNumberError(
  text: string,
  range: {
    min: number
    max: number
  },
  optional = false
): string | undefined {
  const trimmed = text.trim()
  if (trimmed === '')
    return optional ? undefined : t('settings.validation.required')
  const value = Number(trimmed)
  if (!Number.isInteger(value) || value < range.min || value > range.max) {
    return t('settings.validation.wholeNumber', {
      min: range.min,
      max: range.max
    })
  }
  return undefined
}

type SettingsFormProps = {
  initial: HouseholdSettings
  onSubmit: (values: HouseholdSettings) => Promise<void>
  onCancel: () => void
  saveFailed?: boolean
  /** The save failed because there was no signal (#354). */
  offline?: boolean
  /** Why a failed save was refused, when the backend said so. */
  saveProblem?: 'calendarAccessMissing' | 'calendarNotWritable'
  /** Shows the Google Calendar section. */
  calendar?: CalendarContext
}

export function SettingsForm({
  initial,
  onSubmit,
  onCancel,
  saveFailed = false,
  offline = false,
  saveProblem,
  calendar
}: SettingsFormProps) {
  const { t } = useTranslation()
  const form = useForm({
    defaultValues: toFormValues(initial),
    onSubmit: async ({ value }) => {
      await onSubmit(
        fromFormValues(
          value,
          toDinnerCalendar(value, initial.dinnerCalendar, calendar)
        )
      )
    }
  })

  return (
    <form
      noValidate
      className="flex min-h-0 flex-1 flex-col"
      onSubmit={(event) => {
        event.preventDefault()
        void form.handleSubmit().catch(() => {
          // The mutation shows the error.
        })
      }}
    >
      <div className="grid flex-1 content-start gap-8 overflow-y-auto p-4">
        {calendar ? (
          <Section
            title={t('settings.calendar.title')}
            hint={t('settings.calendar.hint')}
          >
            <CalendarProblem
              problem={initial.dinnerCalendar?.problem ?? null}
              access={calendar.access}
            />
            {!calendar.access.granted && !initial.dinnerCalendar ? (
              <ConnectCalendar
                access={calendar.access}
                text={t('settings.calendar.connectToChoose')}
              />
            ) : (
              <>
                <form.Field name="calendarId">
                  {(field) => (
                    <SelectField
                      field={field}
                      label={t('settings.calendar.label')}
                      options={calendarOptions(
                        calendar,
                        initial.dinnerCalendar
                      )}
                      info={t('settings.calendar.info')}
                      assistiveText={calendarAssistiveText(
                        calendar,
                        initial.dinnerCalendar
                      )}
                    />
                  )}
                </form.Field>
                {!calendar.access.granted ? (
                  <ConnectCalendar
                    access={calendar.access}
                    text={t('settings.calendar.connectToSwitch')}
                  />
                ) : null}
                <form.Subscribe selector={(state) => state.values.calendarId}>
                  {(calendarId) =>
                    calendarId ? (
                      <form.Field name="calendarColorId">
                        {(field) => (
                          <SwatchField
                            field={field}
                            label={t('settings.calendar.colorLabel')}
                            options={colorOptions()}
                            assistiveText={t(
                              'settings.calendar.colorAssistive'
                            )}
                          />
                        )}
                      </form.Field>
                    ) : null
                  }
                </form.Subscribe>
              </>
            )}
          </Section>
        ) : null}

        <Section
          title={t('settings.cookingTime.title')}
          hint={t('settings.cookingTime.hint')}
        >
          <div className="grid grid-cols-2 gap-x-4 gap-y-3">
            {WEEKDAYS.map((day) => (
              <form.Field
                key={day}
                name={`maxCookingMinutes.${day}`}
                validators={{
                  onChange: ({ value }) =>
                    wholeNumberError(value, LIMITS.cookingMinutes, true)
                }}
              >
                {(field) => (
                  <NumberField
                    field={field}
                    label={weekdayLabel(day)}
                    unit={t('settings.units.minutes')}
                    placeholder={t('settings.cookingTime.noLimit')}
                  />
                )}
              </form.Field>
            ))}
          </div>
        </Section>

        <Section
          title={t('settings.variety.title')}
          hint={t('settings.variety.hint')}
        >
          <form.Field
            name="proteinGapDays"
            validators={{
              onChange: ({ value }) => wholeNumberError(value, LIMITS.gapDays)
            }}
          >
            {(field) => (
              <NumberField
                field={field}
                label={t('settings.variety.proteinLabel')}
                required
                unit={t('settings.units.days')}
                info={t('settings.variety.proteinInfo')}
                assistiveText={t('settings.variety.proteinAssistive')}
              />
            )}
          </form.Field>
          <form.Field
            name="proteinFamilyGapDays"
            validators={{
              onChange: ({ value }) => wholeNumberError(value, LIMITS.gapDays)
            }}
          >
            {(field) => (
              <NumberField
                field={field}
                label={t('settings.variety.proteinFamilyLabel')}
                required
                unit={t('settings.units.days')}
                info={t('settings.variety.proteinFamilyInfo')}
                assistiveText={t('settings.variety.proteinFamilyAssistive')}
              />
            )}
          </form.Field>
          <form.Field
            name="recipeGapDays"
            validators={{
              onChange: ({ value }) => wholeNumberError(value, LIMITS.gapDays)
            }}
          >
            {(field) => (
              <NumberField
                field={field}
                label={t('settings.variety.recipeLabel')}
                required
                unit={t('settings.units.days')}
              />
            )}
          </form.Field>
          <form.Field
            name="favouriteRecipeGapDays"
            validators={{
              onChange: ({ value }) => wholeNumberError(value, LIMITS.gapDays)
            }}
          >
            {(field) => (
              <NumberField
                field={field}
                label={t('settings.variety.favouriteLabel')}
                required
                unit={t('settings.units.days')}
                info={t('settings.variety.favouriteInfo')}
                assistiveText={t('settings.variety.favouriteAssistive')}
              />
            )}
          </form.Field>
        </Section>

        <Section title={t('settings.shopping.title')}>
          <form.Field name="bigShoppingDay">
            {(field) => (
              <SelectField
                field={field}
                label={t('settings.shopping.bigLabel')}
                required
                options={weekdayOptions()}
                info={t('settings.shopping.bigInfo')}
                assistiveText={t('settings.shopping.bigAssistive')}
              />
            )}
          </form.Field>
          <form.Field name="weeklyShoppingDay">
            {(field) => (
              <SelectField
                field={field}
                label={t('settings.shopping.weeklyLabel')}
                required
                options={weekdayOptions()}
                info={t('settings.shopping.weeklyInfo')}
                assistiveText={t('settings.shopping.weeklyAssistive')}
              />
            )}
          </form.Field>
        </Section>

        <Section title={t('settings.servings.title')}>
          <form.Field
            name="defaultServings"
            validators={{
              onChange: ({ value }) =>
                wholeNumberError(value, LIMITS.defaultServings)
            }}
          >
            {(field) => (
              <NumberField
                field={field}
                label={t('settings.servings.defaultLabel')}
                required
                unit={t('settings.units.pieces')}
                assistiveText={t('settings.servings.defaultAssistive')}
              />
            )}
          </form.Field>
          <form.Field
            name="packTolerancePercent"
            validators={{
              onChange: ({ value }) =>
                wholeNumberError(value, LIMITS.packTolerancePercent)
            }}
          >
            {(field) => (
              <NumberField
                field={field}
                label={t('settings.servings.toleranceLabel')}
                required
                unit="%"
                info={t('settings.servings.toleranceInfo')}
                assistiveText={t('settings.servings.toleranceAssistive')}
              />
            )}
          </form.Field>
          <form.Field name="alwaysMakeLeftovers">
            {(field) => (
              <CheckboxField
                field={field}
                label={t('settings.servings.leftoversLabel')}
                assistiveText={t('settings.servings.leftoversAssistive')}
              />
            )}
          </form.Field>
        </Section>
      </div>

      <div className="grid shrink-0 gap-3 border-t p-4">
        {saveFailed ? (
          <p
            role="alert"
            className="text-destructive text-sm"
          >
            {saveProblem
              ? t(`settings.calendar.${saveProblem}`)
              : offline
                ? t('offline.notSaved')
                : t('settings.saveFailed')}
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
                {isSubmitting ? t('common.saving') : t('common.save')}
              </Button>
            </div>
          )}
        </form.Subscribe>
      </div>
    </form>
  )
}

function calendarOptions(
  calendar: CalendarContext,
  current: DinnerCalendar | null
) {
  const options = [
    {
      value: '',
      label: t('settings.calendar.noSync')
    }
  ]
  const listed = calendar.access.granted ? (calendar.calendars ?? []) : []
  if (current && !listed.some((option) => option.id === current.calendarId)) {
    options.push({
      value: current.calendarId,
      label: current.calendarName
    })
  }
  for (const option of listed) {
    options.push({
      value: option.id,
      label: option.primary
        ? t('settings.calendar.primary', {
            name: option.name
          })
        : option.name
    })
  }
  return options
}

function calendarAssistiveText(
  calendar: CalendarContext,
  current: DinnerCalendar | null
): string {
  if (calendar.access.granted && calendar.calendarsFailed) {
    return t('settings.calendar.loadFailed')
  }
  if (calendar.access.granted && !calendar.calendars) {
    return t('settings.calendar.loading')
  }
  if (current && current.connectedByUserId !== calendar.currentUserId) {
    const name =
      calendar.memberName(current.connectedByUserId) ??
      t('settings.calendar.otherMember')
    return calendar.access.granted
      ? t('settings.calendar.connectedBySwitching', {
          name
        })
      : t('settings.calendar.connectedBy', {
          name
        })
  }
  return t('settings.calendar.assistive')
}

/**
 * Why the dinners aren't reaching the calendar (`DinnerCalendar.problem`).
 * `reconnect` (and a value this build doesn't know) gets a "Koppla igen"
 * button; `calendarUnavailable` asks for a calendar to be picked. Saving the
 * settings clears it, so the banner goes away with the saved answer.
 */
function CalendarProblem({
  problem,
  access
}: {
  problem: DinnerCalendar['problem']
  access: CalendarAccess
}) {
  const { t } = useTranslation()
  const action = calendarProblemAction(problem)
  if (action === 'none') return null
  return (
    <div
      role="alert"
      className="grid justify-items-start gap-2 rounded-md border border-destructive/40 bg-destructive/5 p-3 text-sm"
    >
      <p className="font-medium">
        {action === 'reconnect'
          ? t('settings.calendar.problem.reconnectTitle')
          : t('settings.calendar.problem.unavailableTitle')}
      </p>
      <p>
        {action === 'reconnect'
          ? access.granted
            ? t('settings.calendar.problem.reconnectSave')
            : t('settings.calendar.problem.reconnectText')
          : t('settings.calendar.problem.unavailableText')}
      </p>
      {action === 'reconnect' && !access.granted ? (
        <Button
          type="button"
          variant="outline"
          disabled={access.connecting}
          onClick={() => void access.connect()}
        >
          <CalendarPlusIcon />
          {access.connecting
            ? t('settings.calendar.connecting')
            : t('settings.calendar.reconnect')}
        </Button>
      ) : null}
      {access.failed ? (
        <p className="text-destructive">
          {t('settings.calendar.connectFailed')}
        </p>
      ) : null}
    </div>
  )
}

function ConnectCalendar({
  access,
  text
}: {
  access: CalendarAccess
  text: string
}) {
  const { t } = useTranslation()
  return (
    <div className="grid justify-items-start gap-2">
      <p className="text-muted-foreground text-sm">{text}</p>
      <Button
        type="button"
        variant="outline"
        disabled={access.connecting}
        onClick={() => void access.connect()}
      >
        <CalendarPlusIcon />
        {access.connecting
          ? t('settings.calendar.connecting')
          : t('settings.calendar.connect')}
      </Button>
      {access.failed ? (
        <p
          role="alert"
          className="text-destructive text-sm"
        >
          {t('settings.calendar.connectFailed')}
        </p>
      ) : null}
    </div>
  )
}

function Section({
  title,
  hint,
  children
}: {
  title: string
  hint?: string
  children: ReactNode
}) {
  const id = useId()
  return (
    <section
      className="grid gap-4"
      aria-labelledby={`${id}-title`}
      aria-describedby={hint ? `${id}-hint` : undefined}
    >
      <div className="grid gap-1">
        <h3
          id={`${id}-title`}
          className="font-semibold"
        >
          {title}
        </h3>
        {hint ? (
          <p
            id={`${id}-hint`}
            className="text-muted-foreground text-sm"
          >
            {hint}
          </p>
        ) : null}
      </div>
      {children}
    </section>
  )
}
