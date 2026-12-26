import { useOrganization } from '@clerk/react'
import { useQuery } from '@tanstack/react-query'
import type { TFunction } from 'i18next'
import { useTranslation } from 'react-i18next'
import type { ProblemCode } from '@/api/generated/types.gen'
import { DrawerShell } from '@/components/drawer/DrawerShell'
import { freezerMealsQueryOptions } from '@/features/freezer/meals-api'
import type { Recipe } from '@/features/recipes/api'
import { allSpecialTags } from '@/features/recipes/protein'
import {
  DEFAULT_SETTINGS,
  settingsQueryOptions,
  WEEKDAYS
} from '@/features/settings/settings'
import type { PlanDay } from './api'
import {
  daysBetween,
  formatDay,
  today,
  weekdayIndex,
  weekdayShort
} from './dates'
import { notSourceEvent } from './day-kind'
import { EventForm } from './EventForm'
import { usePlanEdit } from './edits'
import type { PlanEvent } from './events-api'
import { FRIDGE_DAYS } from './leftovers'

/** Which day, and which event on it; kept while the drawer animates closed. */
export type EventTarget = {
  /** YYYY-MM-DD */
  date: string
  /** The event to change. Leave out to add one. */
  event?: PlanEvent
}

type EventDrawerProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  target?: EventTarget
  /** The household's events on the days, and close to them. */
  events: PlanEvent[]
  /** The days leftovers can come from: the plan's, or the calendar's. */
  days: PlanDay[]
  recipes: Recipe[]
}

const CONFLICT_CODES = [
  'eventKindTaken',
  'eventKindsClash',
  'leftoversSourceInUse',
  'leftoversSourceNotCooking',
  'mealReserved'
] as const

/**
 * What went wrong saving: a 409 says which rule the event broke (#207),
 * anything else is a plain failure.
 */
export function conflictMessage(
  code: ProblemCode | undefined,
  t: TFunction
): string {
  return code && (CONFLICT_CODES as readonly string[]).includes(code)
    ? t(
        `planForms.eventDrawer.conflict.${code as (typeof CONFLICT_CODES)[number]}`
      )
    : t('planForms.eventDrawer.saveFailed')
}

/** Adds, changes or removes an event on a day, in a plan or not. */
export function EventDrawer({
  open,
  onOpenChange,
  target,
  events,
  days,
  recipes
}: EventDrawerProps) {
  const { t } = useTranslation()
  const edit = usePlanEdit()
  const { state } = edit
  const { organization } = useOrganization()
  const settings = useQuery({
    ...settingsQueryOptions(organization?.id ?? ''),
    enabled: organization != null
  })
  const meals = useQuery({
    ...freezerMealsQueryOptions(),
    enabled: open
  })
  const setOpen = (next: boolean) => {
    // A failed attempt isn't shown the next time the drawer opens.
    if (!next) edit.reset()
    onOpenChange(next)
  }
  const event = target?.event
  const day = target
    ? `${weekdayShort(target.date)} ${formatDay(target.date)}`
    : ''
  // A past day whose recipe was deleted has no recipe id, only its name.
  const recipeName = (id: string | null, name?: string) =>
    recipes.find((recipe) => recipe.id === id)?.name ??
    name ??
    t('planForms.eventDrawer.removedRecipe')
  const leftovers = event?.kind === 'needLeftovers' ? event.source : undefined

  // Leftovers can come from a day from today on that cooks, at most
  // FRIDGE_DAYS before (#71), or the day the event already has.
  const sourceDays = target
    ? days
        .filter(
          (d) =>
            (d.date >= today() &&
              d.date < target.date &&
              daysBetween(d.date, target.date) <= FRIDGE_DAYS &&
              !notSourceEvent(events.filter((e) => e.date === d.date))) ||
            (leftovers?.from === 'day' && leftovers.date === d.date)
        )
        .map((d) => ({
          date: d.date,
          label: `${weekdayShort(d.date)} ${formatDay(d.date)} · ${
            d.dinner
              ? recipeName(d.dinner.recipeId, d.dinner.recipeName)
              : t('planForms.eventDrawer.noSuggestion')
          }`
        }))
    : []

  // Free meals, and the ones this event already has.
  const freezerMeals = (meals.data ?? [])
    .flatMap((group) => group.meals)
    .filter(
      (meal) =>
        // A box a dinner will freeze, only after that day (#71).
        (meal.plannedFrom === null ||
          (target !== undefined && meal.plannedFrom < target.date)) &&
        (meal.plannedFor === null ||
          (leftovers?.from === 'freezer' &&
            leftovers.mealIds.includes(meal.id)))
    )
    .map((meal) => ({
      id: meal.id,
      label: t('planForms.eventDrawer.mealLabel', {
        recipe: recipeName(meal.recipeId),
        servings: meal.servings
      }),
      description: meal.plannedFrom
        ? t('planForms.eventDrawer.mealFrozenOn', {
            day: `${weekdayShort(meal.plannedFrom).toLowerCase()} ${formatDay(meal.plannedFrom)}`
          })
        : t('planForms.eventDrawer.mealAddedOn', {
            day: formatDay(meal.addedOn)
          })
    }))

  return (
    <DrawerShell
      open={open}
      onOpenChange={setOpen}
      title={
        event
          ? t('planForms.eventDrawer.titleEdit')
          : t('planForms.eventDrawer.titleAdd')
      }
      description={
        target
          ? t('planForms.eventDrawer.description', {
              day
            })
          : undefined
      }
    >
      {open && target ? (
        <EventForm
          key={`${target.date}-${event?.id ?? 'new'}`}
          date={target.date}
          event={event}
          events={events}
          sourceDays={sourceDays}
          freezerMeals={freezerMeals}
          tags={allSpecialTags(recipes)}
          defaultServings={
            settings.data?.defaultServings ?? DEFAULT_SETTINGS.defaultServings
          }
          normalMaxMinutes={
            (settings.data ?? DEFAULT_SETTINGS).maxCookingMinutes[
              WEEKDAYS[weekdayIndex(target.date)]
            ] ?? null
          }
          error={
            state.status !== 'failed'
              ? undefined
              : state.edit.kind === 'deleteEvent'
                ? t('planForms.eventDrawer.removeFailed')
                : conflictMessage(state.problem, t)
          }
          deleting={
            state.status === 'pending' && state.edit.kind === 'deleteEvent'
          }
          onCancel={() => setOpen(false)}
          onDelete={
            event
              ? async () => {
                  if (
                    await edit.run({
                      kind: 'deleteEvent',
                      eventId: event.id
                    })
                  )
                    setOpen(false)
                }
              : undefined
          }
          onSubmit={async (input) => {
            if (
              await edit.run({
                kind: 'saveEvent',
                eventId: event?.id,
                input
              })
            )
              setOpen(false)
          }}
        />
      ) : null}
    </DrawerShell>
  )
}
