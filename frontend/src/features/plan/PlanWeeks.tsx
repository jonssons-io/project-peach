import { Link } from '@tanstack/react-router'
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

type PlanWeeksProps = {
  plan: Plan
  recipes: Recipe[]
  /** Today as YYYY-MM-DD, to mark it. */
  today: string
}

/**
 * The plan day by day, one Monday-to-Sunday row per week. On a phone the
 * week stacks into a list of the plan's own days.
 */
export function PlanWeeks({ plan, recipes, today }: PlanWeeksProps) {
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

function DayCell({
  day,
  recipes,
  isToday
}: {
  day: PlanDay
  recipes: Recipe[]
  isToday: boolean
}) {
  const recipe = day.dinner
    ? recipes.find((r) => r.id === day.dinner?.recipeId)
    : undefined

  return (
    <li
      className={cn(
        'flex min-h-24 gap-3 rounded-lg border bg-card p-2 md:flex-col md:gap-1',
        isToday && 'border-primary ring-1 ring-primary'
      )}
    >
      <div className="flex w-16 shrink-0 flex-col text-xs md:w-auto md:flex-row md:justify-between">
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
      <div className="grid min-w-0 content-start gap-0.5">
        {day.dinner === null ? (
          <p className="text-muted-foreground text-sm italic">Inget förslag</p>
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
              {day.dinner.servings} port · {recipe.cookingMinutes} min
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
      </div>
    </li>
  )
}
