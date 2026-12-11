import { Link } from '@tanstack/react-router'
import {
  ClockIcon,
  PlusIcon,
  RepeatIcon,
  SparklesIcon,
  UsersIcon,
  UtensilsCrossedIcon
} from 'lucide-react'
import { type ReactNode, useEffect, useRef } from 'react'
import type { Recipe } from '@/features/recipes/api'
import { cn } from '@/lib/utils'
import type { Plan, PlanDay } from './api'
import {
  formatDay,
  isoWeek,
  WEEKDAY_HEADERS,
  weekdayShort,
  weeksOf
} from './dates'
import { dayName, EVENT_KIND_LABELS, eventSummary, sortEvents } from './events'
import type { PlanEvent, PlanEventKind } from './events-api'

type PlanWeeksProps = {
  plan: Plan
  recipes: Recipe[]
  /** Today as YYYY-MM-DD, to mark it. Days before it can't change. */
  today: string
  /** The household's events on the plan's days (#61). */
  events?: PlanEvent[]
  /** Opens the drawer to add an event on the day. */
  onAddEvent?: (date: string) => void
  /** Opens the drawer to change or remove the event. */
  onEditEvent?: (event: PlanEvent) => void
  /** YYYY-MM-DD: a day to mark and scroll to, e.g. from a calendar link. */
  highlightDay?: string
}

/**
 * The plan day by day, one Monday-to-Sunday row per week. On a phone the
 * week stacks into a list of the plan's own days.
 */
export function PlanWeeks({
  plan,
  recipes,
  today,
  events = [],
  onAddEvent,
  onEditEvent,
  highlightDay
}: PlanWeeksProps) {
  const byDate = new Map(
    plan.days.map((day) => [
      day.date,
      day
    ])
  )
  const weeks = weeksOf(plan.firstDay, plan.lastDay)

  return (
    <div className="grid gap-4">
      <div
        aria-hidden="true"
        className="hidden grid-cols-7 gap-2 px-1 font-medium text-muted-foreground text-xs md:grid"
      >
        {WEEKDAY_HEADERS.map((weekday) => (
          <span key={weekday}>{weekday}</span>
        ))}
      </div>
      {weeks.map((week) => (
        <section
          key={week[0]}
          aria-label={`Vecka ${isoWeek(week[0])}`}
          className="grid gap-2"
        >
          <h2 className="font-medium text-muted-foreground text-sm">
            Vecka {isoWeek(week[0])}
          </h2>
          <ol className="grid gap-2 md:grid-cols-7">
            {week.map((date) => {
              const day = byDate.get(date)
              return day ? (
                <DayCell
                  key={date}
                  day={day}
                  recipes={recipes}
                  isToday={date === today}
                  events={sortEvents(events.filter((e) => e.date === date))}
                  onAddEvent={
                    onAddEvent && date >= today
                      ? () => onAddEvent(date)
                      : undefined
                  }
                  onEditEvent={date >= today ? onEditEvent : undefined}
                  highlighted={date === highlightDay}
                />
              ) : (
                <li
                  key={date}
                  aria-hidden="true"
                  className="hidden min-h-24 rounded-lg border border-dashed p-2 text-muted-foreground/60 text-xs md:block"
                >
                  {formatDay(date)}
                </li>
              )
            })}
          </ol>
        </section>
      ))}
    </div>
  )
}

const KIND_ICONS: Record<PlanEventKind, ReactNode> = {
  moreServings: <UsersIcon />,
  limitedTime: <ClockIcon />,
  needLeftovers: <RepeatIcon />,
  special: <SparklesIcon />,
  noDinner: <UtensilsCrossedIcon />
}

/** An event on a day: a button when it can be changed. */
function EventChip({
  event,
  onEdit
}: {
  event: PlanEvent
  onEdit?: (event: PlanEvent) => void
}) {
  const className = cn(
    'inline-flex max-w-full items-center gap-1 rounded-full px-2 py-0.5 text-xs [&_svg]:size-3 [&_svg]:shrink-0',
    event.kind === 'special'
      ? 'bg-violet-500/10 text-violet-800 dark:text-violet-300'
      : 'bg-amber-500/15 text-amber-900 dark:text-amber-200'
  )
  const label = `${EVENT_KIND_LABELS[event.kind]}: ${eventSummary(event)}${event.note ? `, ${event.note}` : ''}`
  const content = (
    <>
      {KIND_ICONS[event.kind]}
      <span className="truncate">{eventSummary(event)}</span>
    </>
  )
  return onEdit ? (
    <button
      type="button"
      aria-label={`Ändra händelse: ${label}`}
      title={label}
      onClick={() => onEdit(event)}
      className={cn(
        className,
        'cursor-pointer outline-none hover:brightness-95 focus-visible:ring-[3px] focus-visible:ring-ring/50'
      )}
    >
      {content}
    </button>
  ) : (
    <span
      className={className}
      title={label}
    >
      {content}
      <span className="sr-only">, {label}</span>
    </span>
  )
}

function DayCell({
  day,
  recipes,
  isToday,
  events,
  onAddEvent,
  onEditEvent,
  highlighted = false
}: {
  day: PlanDay
  recipes: Recipe[]
  isToday: boolean
  events: PlanEvent[]
  onAddEvent?: () => void
  onEditEvent?: (event: PlanEvent) => void
  highlighted?: boolean
}) {
  const ref = useRef<HTMLLIElement>(null)
  useEffect(() => {
    if (highlighted) {
      ref.current?.scrollIntoView?.({
        block: 'center'
      })
    }
  }, [
    highlighted
  ])

  const recipe = day.dinner
    ? recipes.find((r) => r.id === day.dinner?.recipeId)
    : undefined
  const noDinner = events.some((e) => e.kind === 'noDinner')
  const leftoversOf = day.dinner?.leftoversOf
  const fromFreezer = day.dinner?.fromFreezer ?? []
  const leftovers = events.find((e) => e.kind === 'needLeftovers')
  const freezerRecipes = [
    ...new Set(fromFreezer.map((portion) => portion.recipeId))
  ]
  const notes = events.flatMap((e) =>
    e.note
      ? [
          e.note
        ]
      : []
  )

  return (
    <li
      ref={ref}
      aria-current={highlighted ? 'date' : undefined}
      className={cn(
        'flex min-h-24 gap-3 rounded-lg border bg-card p-2 md:flex-col md:gap-1',
        isToday && 'border-primary ring-1 ring-primary',
        noDinner && 'bg-muted/50',
        highlighted && 'border-primary bg-primary/10 ring-2 ring-primary'
      )}
    >
      <div className="flex w-16 shrink-0 flex-col text-xs md:w-auto md:flex-row md:items-center md:justify-between">
        <span
          aria-hidden="true"
          className="font-medium md:hidden"
        >
          {weekdayShort(day.date)}
        </span>
        <span className="text-muted-foreground">
          {formatDay(day.date)}
          <span className="sr-only">, {weekdayShort(day.date)}</span>
        </span>
        {isToday ? (
          <span className="font-medium text-primary">Idag</span>
        ) : null}
      </div>
      <div className="grid min-w-0 flex-1 content-start gap-1">
        {events.length > 0 || onAddEvent ? (
          <div className="flex flex-wrap items-center gap-1">
            {events.map((event) => (
              <EventChip
                key={event.id}
                event={event}
                onEdit={onEditEvent}
              />
            ))}
            {onAddEvent && !noDinner ? (
              <button
                type="button"
                aria-label={`Lägg till händelse ${weekdayShort(day.date)} ${formatDay(day.date)}`}
                title="Lägg till händelse"
                onClick={onAddEvent}
                className="inline-flex size-5 cursor-pointer items-center justify-center rounded-full text-muted-foreground outline-none hover:bg-muted hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50 [&_svg]:size-3.5"
              >
                <PlusIcon />
              </button>
            ) : null}
          </div>
        ) : null}
        {noDinner ? (
          <p className="text-muted-foreground text-sm">Ingen middag</p>
        ) : day.dinner === null ? (
          <p className="text-muted-foreground text-sm italic">
            {leftovers?.kind !== 'needLeftovers'
              ? 'Inget förslag'
              : leftovers.source.from === 'freezer'
                ? 'Matlådorna finns inte kvar i frysen'
                : `Inga rester från ${dayName(leftovers.source.date)}`}
          </p>
        ) : fromFreezer.length > 0 ? (
          <>
            <p className="break-words font-medium text-sm leading-snug">
              {freezerRecipes.map((id, index) => {
                const meal = recipes.find((r) => r.id === id)
                return (
                  <span key={id}>
                    {index > 0 ? ' + ' : null}
                    {meal ? (
                      <Link
                        to="/recipes/$recipeId"
                        params={{
                          recipeId: meal.id
                        }}
                        className="hover:underline"
                      >
                        {meal.name}
                      </Link>
                    ) : (
                      'Borttaget recept'
                    )}
                  </span>
                )
              })}
            </p>
            <p className="text-muted-foreground text-xs">
              Från frysen · {day.dinner.servings} port
            </p>
          </>
        ) : recipe ? (
          <>
            <Link
              to="/recipes/$recipeId"
              params={{
                recipeId: recipe.id
              }}
              className="break-words font-medium text-sm leading-snug hover:underline"
            >
              {recipe.name}
            </Link>
            <p className="text-muted-foreground text-xs">
              {leftoversOf
                ? `Rester från ${dayName(leftoversOf)} · ${day.dinner.servings} port`
                : `${day.dinner.servings} port · ${recipe.cookingMinutes} min`}
            </p>
          </>
        ) : (
          <>
            <p className="text-muted-foreground text-sm">Borttaget recept</p>
            <p className="text-muted-foreground text-xs">
              {day.dinner.servings} port
            </p>
          </>
        )}
        {notes.map((note) => (
          <p
            key={note}
            className="break-words text-muted-foreground text-xs italic"
          >
            {note}
          </p>
        ))}
      </div>
    </li>
  )
}
