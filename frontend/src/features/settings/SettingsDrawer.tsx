import { useOrganization, useUser } from '@clerk/react'
import { useForm } from '@tanstack/react-form'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CalendarPlusIcon } from 'lucide-react'
import { type ReactNode, useId } from 'react'
import { DrawerShell } from '@/components/drawer/DrawerShell'
import { CheckboxField } from '@/components/form/CheckboxField'
import { NumberField } from '@/components/form/NumberField'
import { SelectField } from '@/components/form/SelectField'
import { SwatchField } from '@/components/form/SwatchField'
import { Button } from '@/components/ui/button'
import {
  type CalendarAccess,
  useCalendarAccess
} from '@/features/calendar/access'
import {
  calendarsQueryOptions,
  DEFAULT_EVENT_COLOR,
  type DinnerCalendar,
  EVENT_COLORS,
  type GoogleCalendar,
  isEventColorId
} from '@/features/calendar/api'
import {
  type HouseholdSettings,
  LIMITS,
  saveSettings,
  settingsQueryKey,
  settingsQueryOptions,
  WEEKDAY_LABELS,
  WEEKDAYS,
  type Weekday
} from './settings'

const COLOR_OPTIONS = EVENT_COLORS.map((color) => ({
  value: color.id,
  label: color.name,
  color: color.hex
}))

const WEEKDAY_OPTIONS = WEEKDAYS.map((day) => ({
  value: day,
  label: WEEKDAY_LABELS[day]
}))

type SettingsDrawerProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
}

/** The household's planner settings, opened from the profile menu. */
export function SettingsDrawer({ open, onOpenChange }: SettingsDrawerProps) {
  return (
    <DrawerShell
      open={open}
      onOpenChange={onOpenChange}
      title="Inställningar"
      description="Gäller hela hushållet och styr hur planeringen görs."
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
  return <p className="p-4 text-muted-foreground text-sm">Laddar…</p>
}

function LoadedSettings({
  householdId,
  onDone
}: {
  householdId: string
  onDone: () => void
}) {
  const queryClient = useQueryClient()
  const settings = useQuery(settingsQueryOptions(householdId))
  const calendar = useCalendarContext()
  const save = useMutation({
    mutationFn: (values: HouseholdSettings) =>
      saveSettings(householdId, values),
    onSuccess: (saved) => {
      queryClient.setQueryData(settingsQueryKey(householdId), saved)
      onDone()
    }
  })

  if (settings.isPending) return <Loading />

  if (settings.isError) {
    return (
      <div
        role="alert"
        className="grid justify-items-start gap-3 p-4 text-sm"
      >
        <p>Det gick inte att hämta inställningarna.</p>
        <Button
          variant="outline"
          onClick={() => settings.refetch()}
        >
          Försök igen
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

function useCalendarContext(): CalendarContext {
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
    access,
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
  | 'packTolerancePercent'
  | 'defaultServings'
> & {
  maxCookingMinutes: Record<Weekday, string>
  proteinGapDays: string
  proteinFamilyGapDays: string
  recipeGapDays: string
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
    connectedByUserId: calendar?.currentUserId ?? ''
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
  if (trimmed === '') return optional ? undefined : 'Fyll i ett värde.'
  const value = Number(trimmed)
  if (!Number.isInteger(value) || value < range.min || value > range.max) {
    return `Ange ett heltal mellan ${range.min} och ${range.max}.`
  }
  return undefined
}

type SettingsFormProps = {
  initial: HouseholdSettings
  onSubmit: (values: HouseholdSettings) => Promise<void>
  onCancel: () => void
  saveFailed?: boolean
  /** Shows the Google Calendar section. */
  calendar?: CalendarContext
}

export function SettingsForm({
  initial,
  onSubmit,
  onCancel,
  saveFailed = false,
  calendar
}: SettingsFormProps) {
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
            title="Google Kalender"
            hint="Bekräftade middagar läggs in som heldagshändelser med emoji, recept och tillbehör. Foodie skriver bara till kalendern och läser aldrig från den."
          >
            {!calendar.access.granted && !initial.dinnerCalendar ? (
              <ConnectCalendar
                access={calendar.access}
                text="Koppla ditt Google-konto för att välja kalender. Google frågar om lov att se dina kalendrar och lägga in händelser."
              />
            ) : (
              <>
                <form.Field name="calendarId">
                  {(field) => (
                    <SelectField
                      field={field}
                      label="Kalender"
                      options={calendarOptions(
                        calendar,
                        initial.dinnerCalendar
                      )}
                      info="Middagarna skrivs med Google-kontot hos den som valde kalendern."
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
                    text="Vill du byta kalender? Koppla ditt eget Google-konto först."
                  />
                ) : null}
                <form.Subscribe selector={(state) => state.values.calendarId}>
                  {(calendarId) =>
                    calendarId ? (
                      <form.Field name="calendarColorId">
                        {(field) => (
                          <SwatchField
                            field={field}
                            label="Färg"
                            options={COLOR_OPTIONS}
                            assistiveText="För middagarna i kalendern"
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
          title="Matlagningstid"
          hint="Längsta tid att laga mat per veckodag. Lämna tomt för ingen gräns."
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
                    label={WEEKDAY_LABELS[day]}
                    unit="min"
                    placeholder="Ingen gräns"
                  />
                )}
              </form.Field>
            ))}
          </div>
        </Section>

        <Section
          title="Variation"
          hint="Hur många dagar som måste gå innan något får komma tillbaka. Restdagar räknas inte."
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
                label="Samma protein"
                required
                unit="dagar"
                info="Gäller receptets huvudprotein, om det har flera."
                assistiveText="T.ex. bacon"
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
                label="Samma proteinfamilj"
                required
                unit="dagar"
                info="Bacon och fläskfilé hör båda till fläsk och räknas som samma familj."
                assistiveText="T.ex. fläsk"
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
                label="Samma recept"
                required
                unit="dagar"
              />
            )}
          </form.Field>
        </Section>

        <Section title="Handling">
          <form.Field name="bigShoppingDay">
            {(field) => (
              <SelectField
                field={field}
                label="Storhandling"
                required
                options={WEEKDAY_OPTIONS}
                info="Allt till en ny plan handlas den här veckodagen, senast dagen innan planen börjar."
                assistiveText="Inför varje ny plan"
              />
            )}
          </form.Field>
          <form.Field name="weeklyShoppingDay">
            {(field) => (
              <SelectField
                field={field}
                label="Veckohandling"
                required
                options={WEEKDAY_OPTIONS}
                info="Färskvaror för planens kommande vecka handlas den här veckodagen."
                assistiveText="Färskvaror varje vecka"
              />
            )}
          </form.Field>
        </Section>

        <Section title="Portioner och rester">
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
                label="Portioner"
                required
                unit="st"
                assistiveText="Till en vanlig middag"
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
                label="Packtolerans"
                required
                unit="%"
                info="Inom toleransen blir portionerna lite större eller mindre. Utanför den ändras antalet portioner efter paketet."
                assistiveText="Hur mycket ett helt paket får skilja från receptet"
              />
            )}
          </form.Field>
          <form.Field name="alwaysMakeLeftovers">
            {(field) => (
              <CheckboxField
                field={field}
                label="Laga alltid till rester"
                assistiveText="När ett recept passar för rester planeras nästa dag som restdag."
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
            Det gick inte att spara. Försök igen.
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
                {isSubmitting ? 'Sparar…' : 'Spara'}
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
      label: 'Ingen synk'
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
      label: option.primary ? `${option.name} (din huvudkalender)` : option.name
    })
  }
  return options
}

function calendarAssistiveText(
  calendar: CalendarContext,
  current: DinnerCalendar | null
): string {
  if (calendar.access.granted && calendar.calendarsFailed) {
    return 'Det gick inte att hämta dina kalendrar. Stäng och öppna inställningarna igen.'
  }
  if (calendar.access.granted && !calendar.calendars) {
    return 'Hämtar dina kalendrar…'
  }
  if (current && current.connectedByUserId !== calendar.currentUserId) {
    const name =
      calendar.memberName(current.connectedByUserId) ?? 'en annan medlem'
    return calendar.access.granted
      ? `Kopplad av ${name}. Byter du kalender skrivs middagarna med ditt konto.`
      : `Kopplad av ${name}.`
  }
  return 'En befintlig kalender, t.ex. familjens'
}

function ConnectCalendar({
  access,
  text
}: {
  access: CalendarAccess
  text: string
}) {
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
        {access.connecting ? 'Öppnar Google…' : 'Koppla Google Kalender'}
      </Button>
      {access.failed ? (
        <p
          role="alert"
          className="text-destructive text-sm"
        >
          Det gick inte att öppna Google. Försök igen.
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
