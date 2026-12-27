import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Button } from '@/components/ui/button'
import {
  ingredientsQueryOptions,
  proteinFamiliesQueryOptions
} from '@/features/ingredients/api'
import type { Recipe } from '@/features/recipes/api'
import type { Plan, PlanDay } from './api'
import { addDays, daysOf, formatWeekdayAndDay, today as todayOf } from './dates'
import { plannedDaysQueryOptions } from './days-api'
import { EventDrawer, type EventTarget } from './EventDrawer'
import { usePlanEdit } from './edits'
import { eventsQueryOptions } from './events-api'
import { FRIDGE_DAYS } from './leftovers'
import { PlanWeeks } from './PlanWeeks'
import { SlotPickerDrawer } from './SlotPickerDrawer'

/** Every day from `from` to `to`; the ones nobody planned are empty. */
function everyDay(from: string, to: string, planned: PlanDay[]): PlanDay[] {
  const byDate = new Map(
    planned.map((day) => [
      day.date,
      day
    ])
  )
  return daysOf(from, to).map(
    (date) =>
      byDate.get(date) ?? {
        date,
        dinner: null,
        noSuitableOption: null,
        brokenRules: []
      }
  )
}

/**
 * The planned days from `from` to `to`, read with the day-level endpoints,
 * as day cards in the plan's own layout: Monday-to-Sunday rows of the same
 * day cell (#136). It's what the calendar and a page without a plan show.
 * A day from today on picks, changes or removes its dinner, and its
 * conditions (#385); earlier days can't be edited. With `showPast` the weeks start at `from` and the days
 * before today are dimmed.
 */
export function DaysWeeks({
  from,
  to,
  recipes,
  emptyText,
  showPast = false
}: {
  from: string
  to: string
  recipes: Recipe[]
  /** Said above the days when none of them has a dinner. */
  emptyText: string
  showPast?: boolean
}) {
  const { t } = useTranslation()
  const today = todayOf()
  const planned = useQuery(plannedDaysQueryOptions(from, to))
  // For the picker: each recipe's protein and its family.
  const ingredients = useQuery(ingredientsQueryOptions())
  const proteinFamilies = useQuery(proteinFamiliesQueryOptions())
  // A day's conditions: a no-dinner or leftovers day takes no dinner (422), and
  // isn't listed as planned outside a plan, so it'd look empty. Read a little
  // past the shown days: a condition on the 31st can clash with a Rester on the
  // 1st that eats from it, and the other way round (#385).
  const events = useQuery(
    eventsQueryOptions(addDays(from, -FRIDGE_DAYS), addDays(to, FRIDGE_DAYS))
  )
  // The days just before, which a Rester on the first shown days can eat from.
  const before = {
    from: addDays(from, -FRIDGE_DAYS),
    to: addDays(from, -1)
  }
  const plannedBefore = useQuery(
    plannedDaysQueryOptions(before.from, before.to)
  )
  // A day here is the plan's or added by hand: with no plan id, edits.ts
  // sends it to the day itself.
  const edit = usePlanEdit()
  const [eventDrawer, setEventDrawer] = useState<{
    open: boolean
    target?: EventTarget
  }>({
    open: false
  })
  const openEventDrawer = (target: EventTarget) =>
    setEventDrawer({
      open: true,
      target
    })
  // The date stays set while the drawer animates closed.
  const [picker, setPicker] = useState<{
    open: boolean
    date?: string
  }>({
    open: false
  })

  if (planned.isPending) {
    return <p className="text-muted-foreground">{t('planCalendar.loading')}</p>
  }
  if (planned.isError) {
    return (
      <div
        role="alert"
        className="grid justify-items-start gap-3"
      >
        <p>{t('planCalendar.loadFailed')}</p>
        <Button
          variant="outline"
          onClick={() => void planned.refetch()}
        >
          {t('common.retry')}
        </Button>
      </div>
    )
  }

  // Every day of the range is a day card; the ones nobody planned are empty.
  const days = everyDay(from, to, planned.data)
  const daysBefore = everyDay(before.from, before.to, plannedBefore.data ?? [])
  const range: Plan = {
    id: 'days',
    status: 'active',
    firstDay: from,
    lastDay: to,
    keepLaterDinners: null,
    keepHandAddedDinners: null,
    days
  }

  return (
    <>
      {planned.data.every((day) => !day.dinner) ? (
        <p className="text-muted-foreground text-sm">{emptyText}</p>
      ) : null}
      {events.isError ? (
        <div
          role="alert"
          className="flex flex-wrap items-center gap-3 text-sm"
        >
          <p>{t('planPage.errors.events')}</p>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void events.refetch()}
          >
            {t('common.retry')}
          </Button>
        </div>
      ) : null}
      {edit.state.status === 'failed' ? (
        <p
          role="alert"
          className="text-destructive text-sm"
        >
          {t('planPage.errors.clear')}
        </p>
      ) : null}
      <PlanWeeks
        plan={range}
        recipes={recipes}
        today={today}
        events={events.data}
        sourceDays={daysBefore}
        // Added once they are loaded, so a day's other conditions are known.
        onAddEvent={
          events.isSuccess
            ? (date) =>
                openEventDrawer({
                  date
                })
            : undefined
        }
        onEditEvent={(event) =>
          openEventDrawer({
            date: event.date,
            event
          })
        }
        showPast={showPast}
        busy={edit.state.status === 'pending'}
        ingredients={ingredients.data}
        proteinFamilies={proteinFamilies.data}
        onPickRecipe={(date) =>
          setPicker({
            open: true,
            date
          })
        }
        onClear={(date) =>
          edit.run({
            kind: 'clear',
            date
          })
        }
      />
      <EventDrawer
        open={eventDrawer.open}
        target={eventDrawer.target}
        events={events.data ?? []}
        days={[
          ...daysBefore,
          ...days
        ]}
        recipes={recipes}
        onOpenChange={(open) =>
          setEventDrawer((current) => ({
            ...current,
            open
          }))
        }
      />
      <SlotPickerDrawer
        open={picker.open}
        date={picker.date}
        days={days}
        title={
          picker.date
            ? t('planCalendar.drawer.title', {
                day: formatWeekdayAndDay(picker.date)
              })
            : undefined
        }
        recipes={recipes}
        ingredients={ingredients.data}
        proteinFamilies={proteinFamilies.data}
        onOpenChange={(open) =>
          setPicker((current) => ({
            ...current,
            open
          }))
        }
      />
    </>
  )
}
