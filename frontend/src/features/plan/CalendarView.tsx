import { ChevronLeftIcon, ChevronRightIcon } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Button } from '@/components/ui/button'
import type { Recipe } from '@/features/recipes/api'
import { DaysWeeks } from './DaysWeeks'
import {
  addMonths,
  formatMonth,
  monthOf,
  monthRange,
  today as todayOf
} from './dates'

/**
 * A month at a time, from its first to its last day (#136), as the plan's
 * own day cards. Every planned day shows its dinner, whether a plan made it
 * or it was added by hand; a day from today on picks, changes or removes its
 * dinner in a drawer. Earlier days are dimmed and can't be edited. It opens
 * on the current month.
 */
export function CalendarView({ recipes }: { recipes: Recipe[] }) {
  const { t } = useTranslation()
  const today = todayOf()
  const [month, setMonth] = useState(monthOf(today))
  const { first, last } = monthRange(month)

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <Button
          variant="outline"
          size="icon"
          aria-label={t('planCalendar.previousMonth')}
          onClick={() => setMonth(addMonths(month, -1))}
        >
          <ChevronLeftIcon />
        </Button>
        <h2
          aria-live="polite"
          className="min-w-40 text-center font-medium text-lg first-letter:uppercase"
        >
          {formatMonth(month)}
        </h2>
        <Button
          variant="outline"
          size="icon"
          aria-label={t('planCalendar.nextMonth')}
          onClick={() => setMonth(addMonths(month, 1))}
        >
          <ChevronRightIcon />
        </Button>
        {month !== monthOf(today) ? (
          <Button
            variant="ghost"
            onClick={() => setMonth(monthOf(today))}
          >
            {t('planCalendar.today')}
          </Button>
        ) : null}
      </div>
      <DaysWeeks
        key={month}
        from={first}
        to={last}
        recipes={recipes}
        emptyText={t('planCalendar.emptyMonth', {
          month: formatMonth(month)
        })}
        showPast
      />
    </div>
  )
}
