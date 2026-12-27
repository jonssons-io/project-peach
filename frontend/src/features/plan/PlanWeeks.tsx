import {
  type Announcements,
  DndContext,
  type DragEndEvent,
  DragOverlay,
  type DragStartEvent,
  KeyboardSensor,
  PointerSensor,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors
} from '@dnd-kit/core'
import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import {
  ArrowRightLeftIcon,
  CalendarPlusIcon,
  ClockIcon,
  CookingPotIcon,
  EllipsisIcon,
  GripVerticalIcon,
  HandPlatterIcon,
  MicrowaveIcon,
  PlusIcon,
  RepeatIcon,
  ShuffleIcon,
  SparklesIcon,
  Trash2Icon,
  TriangleAlertIcon,
  UsersIcon,
  UtensilsCrossedIcon
} from 'lucide-react'
import { type ReactNode, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuButtonGroup,
  DropdownMenuButtonItem,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
  DropdownMenuTrigger
} from '@/components/ui/dropdown-menu'
import {
  Popover,
  PopoverContent,
  PopoverTrigger
} from '@/components/ui/popover'
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger
} from '@/components/ui/tooltip'
import type { FreezerMeal } from '@/features/freezer/meals-api'
import type { Ingredient, ProteinFamily } from '@/features/ingredients/api'
import { FROZEN_TEXT, FrozenIcon } from '@/features/ingredients/icons'
import {
  type PreferredSide,
  type Recipe,
  type SideRef,
  sideKey
} from '@/features/recipes/api'
import { cookingTime } from '@/features/recipes/labels'
import { MainSideIcon, SideIcon } from '@/features/recipes/RecipeDetails'
import { sideName } from '@/features/recipes/SidePicker'
import { longestMinutes, sameSide, sideRef } from '@/features/recipes/sides'
import { t as translate } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import type {
  Plan,
  PlanDay,
  PlanDayExtra,
  PlanDaySides,
  PlanDinner
} from './api'
import {
  formatDay,
  formatWeekdayAndDay,
  isoWeek,
  weekdayHeaders,
  weekdayShort,
  weekdayShortLower,
  weeksOf
} from './dates'
import { dayAllows, dayKind } from './day-kind'
import { candidatesQueryOptions } from './days-api'
import {
  dayName,
  eventKindLabel,
  eventSummary,
  eventTitle,
  sortEvents
} from './events'
import type { PlanEvent, PlanEventKind } from './events-api'
import { packsSummary, plannedPackLines } from './freezer-packs'
import { leftoversDaysFor } from './leftovers'
import {
  canHaveWithoutCooking,
  hasNoCooking,
  sideNeedsCooking
} from './no-cooking'
import {
  candidateRuleLabel,
  needsCookingLines,
  noSuitableOptionLines
} from './slot-rules'
import { joinSwedish } from './unused-bought'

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
  /** Opens the empty-slot picker for an empty day (#65). */
  onPickRecipe?: (date: string) => void
  /**
   * Opens a recipe in a drawer (#67), with the day's servings. Without it,
   * recipe names link to the recipe page.
   */
  onOpenRecipe?: (recipeId: string, date: string, servings: number) => void
  /** YYYY-MM-DD: a day to mark and scroll to, e.g. from a calendar link. */
  highlightDay?: string
  /**
   * For naming the proteins in a day's broken rules (#67), and the
   * ingredients of the freezer packs a dinner uses (#69).
   */
  ingredients?: Ingredient[]
  proteinFamilies?: ProteinFamily[]
  /**
   * Swaps two days' dinners, or moves a dinner to an empty day (#67). Days
   * can be dragged, or moved from their menu, only when it is given.
   */
  onSwap?: (from: string, to: string) => void
  /** Nytt förslag: another recipe that passes the day's rules (#67). */
  onReroll?: (date: string) => void
  /** Takes the day's dinner away, leaving the day empty. */
  onClear?: (date: string) => void
  /**
   * Byt tillbehör: the day's sides, of the recipe's (#73, #338), and on a
   * leftovers day whether one is leftovers or made that day (#341).
   */
  onSetSides?: (date: string, sides: PlanDaySides['sides']) => void
  /** Days outside the plan that its leftovers days eat from (#341). */
  sourceDays?: PlanDay[]
  /** Picks where a day's extra servings go (#71). */
  onSetExtra?: (date: string, extra: PlanDayExtra) => void
  /**
   * The boxes the plans will freeze (#71), to show the day that eats each
   * one; a box a day eats keeps its dinner's Frys in.
   */
  plannedMeals?: FreezerMeal[]
  /** While an edit is saved: days can't be dragged or changed meanwhile. */
  busy?: boolean
  /**
   * Starts at the plan's first day instead of today's week, and dims the
   * days before today: a month of the calendar (#136).
   */
  showPast?: boolean
}

/** A day as a leftovers line names it, e.g. "tis 15" (#71). */
const shortDay = (date: string) =>
  translate('planWeeks.shortDay', {
    weekday: weekdayShortLower(date),
    date: Number(date.slice(8))
  })

/** "tis 15 dec", for the middle of a sentence. */
const dayText = (date: string) => formatWeekdayAndDay(date)

const announcements: Announcements = {
  onDragStart: ({ active }) =>
    translate('planWeeks.drag.pickedUp', {
      day: dayText(String(active.id))
    }),
  onDragOver: ({ active, over }) =>
    over
      ? translate('planWeeks.drag.over', {
          day: dayText(String(active.id)),
          over: dayText(String(over.id))
        })
      : translate('planWeeks.drag.overNothing', {
          day: dayText(String(active.id))
        }),
  onDragEnd: ({ active, over }) =>
    over && over.id !== active.id
      ? translate('planWeeks.drag.moved', {
          day: dayText(String(active.id)),
          to: dayText(String(over.id))
        })
      : translate('planWeeks.drag.stayed', {
          day: dayText(String(active.id))
        }),
  onDragCancel: ({ active }) =>
    translate('planWeeks.drag.cancelled', {
      day: dayText(String(active.id))
    })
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
  onPickRecipe,
  onOpenRecipe,
  highlightDay,
  ingredients,
  proteinFamilies,
  onSwap,
  onReroll,
  onClear,
  onSetSides,
  sourceDays = [],
  onSetExtra,
  plannedMeals = [],
  busy = false,
  showPast = false
}: PlanWeeksProps) {
  const { t } = useTranslation()
  const byDate = new Map(
    plan.days.map((day) => [
      day.date,
      day
    ])
  )
  // The view starts at today's week, not the plan's first day (a merged
  // plan can be long; "today is the starting point").
  const weeks = weeksOf(
    showPast || plan.firstDay > today ? plan.firstDay : today,
    plan.lastDay
  )
  const eventsOn = (date: string) =>
    sortEvents(events.filter((e) => e.date === date))
  const kindOf = (day: PlanDay) => dayKind(day.dinner, eventsOn(day.date))
  const allows = (day: PlanDay) => dayAllows(kindOf(day))
  // The days that eat a cooking day's leftovers (#71): the day its extra
  // names, or the days a Rester condition takes from it (the extra is null
  // there, as the condition decides).
  const leftoversTo = new Map<string, LeftoversTo[]>()
  const eater = (date: string): LeftoversTo => ({
    date,
    sides: (byDate.get(date)?.dinner?.sides ?? []).filter((s) => s.leftovers)
  })
  for (const day of plan.days) {
    const extra = day.dinner?.extra
    if (extra?.use === 'day' && extra.date) {
      leftoversTo.set(day.date, [
        eater(extra.date)
      ])
    } else if (
      day.dinner?.leftoversOf &&
      kindOf(day) === 'conditionLeftovers'
    ) {
      const source = day.dinner.leftoversOf
      leftoversTo.set(source, [
        ...(leftoversTo.get(source) ?? []),
        eater(day.date)
      ])
    }
  }

  // Editing (#67): only days from today on, and not while an edit is saved.
  const editable = (day: PlanDay) => !busy && day.date >= today
  // A day that cooks its own recipe can be moved to another day that takes
  // one (#67, #315): it swaps with a cooking day, and replaces an empty day
  // or the planner's leftovers or ready-made meals.
  const canMove = (day: PlanDay) =>
    !!onSwap && editable(day) && allows(day).swapFrom
  const canReceive = (day: PlanDay) =>
    !!onSwap && day.date >= today && allows(day).swapTo
  // A dinner can't come to a day without cooking that can't have it (#342),
  // in either direction of a swap: the server refuses it.
  const canTake = (to: PlanDay, from: PlanDay) => {
    const recipe = recipes.find((r) => r.id === from.dinner?.recipeId)
    return (
      kindOf(from) !== 'cooking' ||
      !recipe ||
      !hasNoCooking(eventsOn(to.date)) ||
      canHaveWithoutCooking(recipe, recipes, from.dinner?.sides)
    )
  }
  const canSwap = (from: PlanDay, to: PlanDay) =>
    canReceive(to) && canTake(to, from) && canTake(from, to)
  // The day that eats the box a day's dinner will freeze, if any (#71).
  const eatenOn = (date: string) =>
    plannedMeals.find((meal) => meal.plannedFrom === date)?.plannedFor ??
    undefined
  // Where a cooking day's extra servings can go (#71), when they can change.
  const extraChangeFor = (date: string): ExtraChange | undefined => {
    const day = byDate.get(date)
    const extra = day?.dinner?.extra
    if (!onSetExtra || !day || !editable(day) || !allows(day).extra || !extra)
      return undefined
    return {
      days: leftoversDaysFor(plan.days, date, events, today).map((other) => ({
        date: other.date,
        replaces:
          other.dinner && !other.dinner.leftoversOf
            ? (recipes.find((r) => r.id === other.dinner?.recipeId)?.name ??
              t('planWeeks.removedRecipe'))
            : undefined
      })),
      freezable: !!recipes.find((r) => r.id === day.dinner?.recipeId)
        ?.freezable,
      current: extra.use === 'day' ? (extra.date ?? 'none') : extra.use,
      eatenOn: extra.use === 'freezer' ? eatenOn(date) : undefined,
      onChange: (choice) => onSetExtra(date, choice)
    }
  }
  // A day with a dinner the planner or the household can replace gets a new
  // recipe, or none (#67, #71, #240). An empty day is filled from the picker
  // instead: there is nothing to re-roll or take away (#315).
  const replaceable = (day: PlanDay) =>
    editable(day) && allows(day).reroll && kindOf(day) !== 'empty'

  const [dragging, setDragging] = useState<string>()
  const draggedDay = dragging ? byDate.get(dragging) : undefined
  const sensors = useSensors(
    useSensor(PointerSensor, {
      activationConstraint: {
        distance: 4
      }
    }),
    useSensor(KeyboardSensor)
  )
  const handleDragStart = ({ active }: DragStartEvent) =>
    setDragging(String(active.id))
  const handleDragEnd = ({ active, over }: DragEndEvent) => {
    setDragging(undefined)
    if (over && over.id !== active.id) {
      onSwap?.(String(active.id), String(over.id))
    }
  }
  const draggedRecipe = recipes.find(
    (r) => r.id === (dragging && byDate.get(dragging)?.dinner?.recipeId)
  )

  return (
    <DndContext
      sensors={sensors}
      accessibility={{
        announcements,
        screenReaderInstructions: {
          draggable: t('planWeeks.drag.instructions')
        }
      }}
      onDragStart={handleDragStart}
      onDragEnd={handleDragEnd}
      onDragCancel={() => setDragging(undefined)}
    >
      <div className="grid gap-4">
        <div
          aria-hidden="true"
          className="hidden grid-cols-7 gap-2 px-1 font-medium text-muted-foreground text-xs md:grid"
        >
          {weekdayHeaders().map((weekday) => (
            <span key={weekday}>{weekday}</span>
          ))}
        </div>
        {weeks.map((week) => (
          <section
            key={week[0]}
            aria-label={t('planWeeks.week', {
              week: isoWeek(week[0])
            })}
            className="grid gap-2"
          >
            <h2 className="font-medium text-muted-foreground text-sm">
              {t('planWeeks.week', {
                week: isoWeek(week[0])
              })}
            </h2>
            <ol className="grid gap-2 md:grid-cols-7">
              {week.map((date) => {
                const day = byDate.get(date)
                return day ? (
                  <DayCell
                    key={date}
                    planId={plan.id}
                    confirmed={plan.status === 'active'}
                    day={day}
                    recipes={recipes}
                    isToday={date === today}
                    events={eventsOn(date)}
                    onAddEvent={
                      onAddEvent && date >= today
                        ? () => onAddEvent(date)
                        : undefined
                    }
                    onEditEvent={date >= today ? onEditEvent : undefined}
                    onPickRecipe={
                      onPickRecipe && date >= today
                        ? () => onPickRecipe(date)
                        : undefined
                    }
                    highlighted={date === highlightDay}
                    dimmed={showPast && date < today}
                    leftoversTo={leftoversTo.get(date) ?? []}
                    sourceSides={
                      [
                        ...plan.days,
                        ...sourceDays
                      ].find((d) => d.date === day.dinner?.leftoversOf)?.dinner
                        ?.sides
                    }
                    sourceExtra={
                      day.dinner?.leftoversOf
                        ? extraChangeFor(day.dinner.leftoversOf)
                        : undefined
                    }
                    onOpenRecipe={
                      onOpenRecipe
                        ? (recipeId, servings) =>
                            onOpenRecipe(recipeId, date, servings)
                        : undefined
                    }
                    names={{
                      ingredients,
                      proteinFamilies,
                      recipes
                    }}
                    move={
                      onSwap && canMove(day)
                        ? {
                            targets: plan.days.filter(
                              (other) =>
                                other.date !== date && canSwap(day, other)
                            ),
                            onSwap: (to) => onSwap(date, to)
                          }
                        : undefined
                    }
                    onReroll={
                      onReroll && replaceable(day)
                        ? () => onReroll(date)
                        : undefined
                    }
                    onClear={
                      onClear && replaceable(day)
                        ? () => onClear(date)
                        : undefined
                    }
                    onSetSides={
                      onSetSides && editable(day) && allows(day).side
                        ? (sides) => onSetSides(date, sides)
                        : undefined
                    }
                    changeExtra={extraChangeFor(date)}
                    frozenEatenOn={eatenOn(date)}
                    receive={
                      draggedDay !== undefined &&
                      dragging !== date &&
                      canSwap(draggedDay, day)
                    }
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
      {/* No drop animation: it would fly back before the days swap. */}
      <DragOverlay dropAnimation={null}>
        {dragging ? (
          <div className="flex items-center gap-2 rounded-lg border bg-background px-3 py-2 font-medium text-sm shadow-lg">
            <GripVerticalIcon className="size-4 text-muted-foreground" />
            {draggedRecipe?.name ?? t('planWeeks.removedRecipe')}
          </div>
        ) : null}
      </DragOverlay>
    </DndContext>
  )
}

/** A day that eats a cooking day's leftovers, and the sides it eats (#341). */
type LeftoversTo = {
  date: string
  sides: SideRef[]
}

type DayMove =
  | {
      /** The days the dinner can move to. */
      targets: PlanDay[]
      onSwap: (to: string) => void
    }
  | undefined

/** The grip that drags a day's dinner to another day (#67). */
function DragGrip({ date }: { date: string }) {
  const { t } = useTranslation()
  const { setNodeRef, attributes, listeners } = useDraggable({
    id: date
  })
  return (
    <button
      ref={setNodeRef}
      type="button"
      {...attributes}
      {...listeners}
      aria-label={t('planWeeks.drag.gripLabel', {
        day: dayText(date)
      })}
      title={t('planWeeks.drag.gripTitle')}
      className={cn(
        iconButton,
        '-ml-1 cursor-grab touch-none active:cursor-grabbing'
      )}
    >
      <GripVerticalIcon />
    </button>
  )
}

const iconButton =
  'flex size-6 shrink-0 items-center justify-center rounded-md text-muted-foreground outline-none hover:bg-accent hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50 [&_svg]:size-4'

/** Everything a day can do, in one menu (#67). */
function DayMenu({
  planId,
  date,
  current,
  fromFreezer,
  recipes,
  move,
  onReroll,
  onClear,
  onPickRecipe,
  onAddEvent,
  editEvents,
  changeSide,
  changeExtra
}: {
  planId: string
  date: string
  /** The recipe the day cooks now. */
  current?: string
  /** The day eats ready-made meals the planner chose (#240). */
  fromFreezer?: boolean
  recipes: Recipe[]
  move?: DayMove
  onReroll?: () => void
  onClear?: () => void
  /** The sides to choose between, and the day's sides (#73). */
  changeSide?: SideChange
  changeExtra?: ExtraChange
  onPickRecipe?: () => void
  onAddEvent?: () => void
  /** The day's conditions, to edit from the menu. */
  editEvents?: {
    events: PlanEvent[]
    onEdit: (event: PlanEvent) => void
  }
}) {
  const { t } = useTranslation()
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        aria-label={t('planWeeks.menu.label', {
          day: dayText(date)
        })}
        className={cn(iconButton, '-mr-1 cursor-pointer')}
      >
        <EllipsisIcon />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {onReroll ? (
          <RerollItem
            planId={planId}
            date={date}
            current={current}
            fromFreezer={fromFreezer}
            onReroll={onReroll}
          />
        ) : null}
        {onPickRecipe ? (
          <DropdownMenuItem onSelect={onPickRecipe}>
            <PlusIcon />
            {t('planWeeks.pickRecipe')}
          </DropdownMenuItem>
        ) : null}
        {changeSide ? <SideItem {...changeSide} /> : null}
        {changeExtra ? <ExtraItem {...changeExtra} /> : null}
        {move ? (
          <DropdownMenuSub>
            <DropdownMenuSubTrigger disabled={move.targets.length === 0}>
              <ArrowRightLeftIcon />
              {t('planWeeks.menu.moveTo')}
            </DropdownMenuSubTrigger>
            <DropdownMenuSubContent className="max-h-72">
              {move.targets.map((target) => {
                const name = target.dinner
                  ? (recipes.find((r) => r.id === target.dinner?.recipeId)
                      ?.name ?? t('planWeeks.removedRecipe'))
                  : t('planWeeks.menu.emptyDay')
                return (
                  <DropdownMenuItem
                    key={target.date}
                    onSelect={() => move.onSwap(target.date)}
                  >
                    <span className="w-20 shrink-0">
                      {dayText(target.date)}
                    </span>
                    <span className="truncate text-muted-foreground">
                      {name}
                    </span>
                  </DropdownMenuItem>
                )
              })}
            </DropdownMenuSubContent>
          </DropdownMenuSub>
        ) : null}
        {editEvents ? (
          <DropdownMenuSub>
            <DropdownMenuSubTrigger>
              <CalendarPlusIcon />
              {t('planWeeks.menu.editConditions')}
            </DropdownMenuSubTrigger>
            <DropdownMenuSubContent>
              {editEvents.events.map((event) => (
                <DropdownMenuItem
                  key={event.id}
                  onSelect={() => editEvents.onEdit(event)}
                >
                  {KIND_ICONS[event.kind]}
                  <span className="truncate">{eventTitle(event)}</span>
                </DropdownMenuItem>
              ))}
              {onAddEvent ? (
                <>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem onSelect={onAddEvent}>
                    <PlusIcon />
                    {t('planWeeks.menu.addCondition')}
                  </DropdownMenuItem>
                </>
              ) : null}
            </DropdownMenuSubContent>
          </DropdownMenuSub>
        ) : onAddEvent ? (
          <DropdownMenuItem onSelect={onAddEvent}>
            <CalendarPlusIcon />
            {t('planWeeks.menu.addCondition')}
          </DropdownMenuItem>
        ) : null}
        {onClear ? (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuItem onSelect={onClear}>
              <Trash2Icon />
              {t('planWeeks.menu.removeDinner')}
            </DropdownMenuItem>
          </>
        ) : null}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

/** What Byt tillbehör offers on a day (#73, #338). */
type SideChange = {
  /** The recipe's sides, with their names. */
  options: {
    side: PreferredSide
    name: string
  }[]
  current: PlanDinner['sides']
  /**
   * On a leftovers day, the sides its cooking day has: those can be eaten as
   * leftovers or made that day (#341).
   */
  cooked?: SideRef[]
  onChange: (sides: PlanDaySides['sides']) => void
}

const NO_SIDE = 'none'

/**
 * Byt tillbehör (#338): the sides served every time, each switched on or
 * off for the day, and the varied ones to choose one of, or none. On a
 * leftovers day a side the day has can also be switched between Rester and
 * Laga ny (#341).
 */
function SideItem({ options, current, cooked, onChange }: SideChange) {
  const { t } = useTranslation()
  const isOn = (side: PreferredSide) => current.some((c) => sameSide(c, side))
  const always = options.filter(({ side }) => side.always)
  const varied = options.filter(({ side }) => !side.always)
  const chosen = varied.find(({ side }) => isOn(side))
  // Always all of the day's sides, in the recipe's order.
  const set = (on: (side: PreferredSide) => boolean) =>
    onChange(
      options
        .map((option) => option.side)
        .filter(on)
        .map(sideRef)
    )
  // On a phone the buttons go under the name: beside it they don't fit.
  const eatOrMake = ({ side, name }: SideChange['options'][number]) => {
    const has = current.find((c) => sameSide(c, side))
    if (!has || !(has.leftovers || cooked?.some((c) => sameSide(c, side))))
      return null
    return (
      <DropdownMenuButtonGroup
        aria-label={t('planWeeks.menu.eatOrMake', {
          side: name
        })}
        className="mr-1 mb-1 ml-8 sm:mb-0 sm:ml-0"
        value={has.leftovers ? 'eat' : 'make'}
        onValueChange={(value) =>
          // Only the switched side says so: the others keep what they have.
          onChange(
            options
              .filter((option) => isOn(option.side))
              .map((option) =>
                sameSide(option.side, side)
                  ? {
                      ...sideRef(side),
                      leftovers: value === 'eat'
                    }
                  : sideRef(option.side)
              )
          )
        }
      >
        <DropdownMenuButtonItem value="eat">
          {t('planWeeks.menu.eatLeftovers')}
        </DropdownMenuButtonItem>
        <DropdownMenuButtonItem value="make">
          {t('planWeeks.menu.makeFresh')}
        </DropdownMenuButtonItem>
      </DropdownMenuButtonGroup>
    )
  }
  return (
    <DropdownMenuSub>
      <DropdownMenuSubTrigger>
        <SideIcon />
        {t('planWeeks.menu.changeSide')}
      </DropdownMenuSubTrigger>
      <DropdownMenuSubContent className="max-h-72 max-w-(--radix-dropdown-menu-content-available-width)">
        {always.length > 0 ? (
          <DropdownMenuGroup>
            <DropdownMenuLabel>
              {t('planWeeks.menu.alwaysSides')}
            </DropdownMenuLabel>
            {always.map(({ side, name }) => (
              <div
                key={sideKey(side)}
                className="flex flex-wrap items-center gap-x-2 sm:flex-nowrap"
              >
                <DropdownMenuCheckboxItem
                  className="min-w-0 basis-full sm:flex-1"
                  checked={isOn(side)}
                  onCheckedChange={(checked) =>
                    set((other) =>
                      sameSide(other, side) ? checked : isOn(other)
                    )
                  }
                >
                  <span className="truncate">{name}</span>
                </DropdownMenuCheckboxItem>
                {eatOrMake({
                  side,
                  name
                })}
              </div>
            ))}
          </DropdownMenuGroup>
        ) : null}
        {always.length > 0 && varied.length > 0 ? (
          <DropdownMenuSeparator />
        ) : null}
        {varied.length > 0 ? (
          <DropdownMenuRadioGroup
            value={chosen ? sideKey(chosen.side) : NO_SIDE}
            onValueChange={(value) =>
              set((other) =>
                other.always ? isOn(other) : sideKey(other) === value
              )
            }
          >
            <DropdownMenuLabel>
              {t('planWeeks.menu.variedSides')}
            </DropdownMenuLabel>
            {varied.map(({ side, name }) => (
              <div
                key={sideKey(side)}
                className="flex flex-wrap items-center gap-x-2 sm:flex-nowrap"
              >
                <DropdownMenuRadioItem
                  className="min-w-0 basis-full sm:flex-1"
                  value={sideKey(side)}
                >
                  <span className="truncate">{name}</span>
                </DropdownMenuRadioItem>
                {eatOrMake({
                  side,
                  name
                })}
              </div>
            ))}
            <DropdownMenuRadioItem value={NO_SIDE}>
              {t('planWeeks.menu.noVariedSide')}
            </DropdownMenuRadioItem>
          </DropdownMenuRadioGroup>
        ) : null}
      </DropdownMenuSubContent>
    </DropdownMenuSub>
  )
}

/** What the Rester submenu offers on a cooking day (#71). */
type ExtraChange = {
  /** The days that can eat the leftovers, and the dinner each would lose. */
  days: {
    date: string
    replaces?: string
  }[]
  freezable: boolean
  /** The day that eats them, `freezer` or `none`. */
  current: string
  /**
   * The later day that eats the frozen box, which keeps Frys in: the other
   * choices are disabled until that day's Rester changes.
   */
  eatenOn?: string
  onChange: (extra: PlanDayExtra) => void
}

/**
 * Rester: where the dinner's extra servings go, one day within the fridge
 * window, the freezer, or nowhere (#71).
 */
function ExtraItem(change: ExtraChange) {
  const { t } = useTranslation()
  return (
    <DropdownMenuSub>
      <DropdownMenuSubTrigger>
        <RepeatIcon />
        {t('planWeeks.menu.leftovers')}
      </DropdownMenuSubTrigger>
      <DropdownMenuSubContent className="max-h-72">
        <ExtraOptions {...change} />
      </DropdownMenuSubContent>
    </DropdownMenuSub>
  )
}

/** The Rester choices, checked at the current one (#71). */
function ExtraOptions({
  days,
  freezable,
  current,
  eatenOn,
  onChange
}: ExtraChange) {
  const { t } = useTranslation()
  return (
    <DropdownMenuRadioGroup
      value={current}
      onValueChange={(value) =>
        onChange(
          value === 'freezer' || value === 'none'
            ? {
                use: value
              }
            : {
                use: 'day',
                date: value
              }
        )
      }
    >
      {days.map((day) => (
        <DropdownMenuRadioItem
          key={day.date}
          value={day.date}
          disabled={!!eatenOn}
        >
          <span className="flex flex-col">
            <span>
              {t('planWeeks.extra.eatOn', {
                day: dayText(day.date)
              })}
            </span>
            {day.replaces ? (
              <span className="text-muted-foreground text-xs">
                {t('planWeeks.extra.insteadOf', {
                  name: day.replaces
                })}
              </span>
            ) : null}
          </span>
        </DropdownMenuRadioItem>
      ))}
      {freezable ? (
        <DropdownMenuRadioItem value="freezer">
          <span className="flex flex-col">
            <span>{t('planWeeks.extra.freeze')}</span>
            {eatenOn ? (
              <span className="text-muted-foreground text-xs">
                {t('planWeeks.extra.boxEatenOn', {
                  day: dayText(eatenOn)
                })}
              </span>
            ) : null}
          </span>
        </DropdownMenuRadioItem>
      ) : null}
      {days.length > 0 || freezable ? <DropdownMenuSeparator /> : null}
      <DropdownMenuRadioItem
        value="none"
        disabled={!!eatenOn}
      >
        {t('planWeeks.extra.none')}
      </DropdownMenuRadioItem>
    </DropdownMenuRadioGroup>
  )
}

/**
 * A footer line about leftovers (#71). It opens the Rester choices when
 * they can change, and is plain text otherwise.
 */
function ExtraLine({
  change,
  className,
  icon,
  text
}: {
  change?: ExtraChange
  className: string
  icon: ReactNode
  text: string
}) {
  const { t } = useTranslation()
  if (!change) {
    return (
      <p className={className}>
        {icon}
        {text}
      </p>
    )
  }
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        aria-label={t('planWeeks.extra.change', {
          text
        })}
        className={cn(
          className,
          'cursor-pointer rounded-sm outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50'
        )}
      >
        {icon}
        {text}
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start">
        <ExtraOptions {...change} />
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

/**
 * Nytt förslag, disabled when no other recipe passes the day's rules. It
 * mounts with the open menu, so the candidates (#65) are read only then.
 */
function RerollItem({
  planId,
  date,
  current,
  fromFreezer,
  onReroll
}: {
  planId: string
  date: string
  current?: string
  /**
   * A planner freezer day can get other ready-made meals even when no recipe
   * passes (#240), so Nytt förslag stays usable.
   */
  fromFreezer?: boolean
  onReroll: () => void
}) {
  const { t } = useTranslation()
  const candidates = useQuery(candidatesQueryOptions(planId, date))
  // Until the candidates are in, the item stays usable; a failed re-roll
  // shows an alert instead.
  const none =
    !fromFreezer &&
    candidates.isSuccess &&
    !candidates.isFetching &&
    !candidates.data.some(
      (c) => c.recipeId !== current && c.brokenRules.length === 0
    )
  const item = (
    <DropdownMenuItem
      disabled={none}
      onSelect={onReroll}
    >
      <ShuffleIcon />
      {t('planWeeks.menu.reroll')}
      {none ? (
        <span className="sr-only">, {t('planWeeks.menu.noOtherRecipe')}</span>
      ) : null}
    </DropdownMenuItem>
  )
  return none ? (
    <Tooltip>
      {/* A disabled item takes no pointer events, so the wrapper does. */}
      <TooltipTrigger asChild>
        <div>{item}</div>
      </TooltipTrigger>
      <TooltipContent side="left">
        {t('planWeeks.menu.noOtherRecipe')}
      </TooltipContent>
    </Tooltip>
  ) : (
    item
  )
}

/** A recipe's name: opens it in a drawer, or links to its page. */
function RecipeName({
  recipe,
  onOpen
}: {
  recipe: Recipe
  onOpen?: () => void
}) {
  return onOpen ? (
    <button
      type="button"
      onClick={onOpen}
      className="cursor-pointer break-words rounded-sm text-left outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50"
    >
      {recipe.name}
    </button>
  ) : (
    <Link
      to="/recipes/$recipeId"
      params={{
        recipeId: recipe.id
      }}
      className="hover:underline"
    >
      {recipe.name}
    </Link>
  )
}

/**
 * The side under a dinner's name (#73). A side recipe opens like the
 * dinner: in the drawer, or as a link to its page when given its id.
 */
function SideLine({
  name,
  always,
  onOpen
}: {
  name: string
  /** Always served with the main, or the varied one (#338). */
  always: boolean
  /** Opens the side recipe, or its id to link to; none for an ingredient. */
  onOpen?: (() => void) | string
}) {
  const { t } = useTranslation()
  const label = (
    <>
      <span className="sr-only">
        {t(
          always ? 'planWeeks.side.srPrefix' : 'planWeeks.side.srPrefixVaried'
        )}{' '}
      </span>
      {name}
    </>
  )
  return (
    <p className="flex items-start gap-1 text-muted-foreground leading-snug">
      <MainSideIcon
        always={always}
        className="mt-px size-3.5 shrink-0"
      />
      {typeof onOpen === 'function' ? (
        <button
          type="button"
          onClick={onOpen}
          className="cursor-pointer break-words rounded-sm text-left outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50"
        >
          {label}
        </button>
      ) : onOpen ? (
        <Link
          to="/recipes/$recipeId"
          params={{
            recipeId: onOpen
          }}
          className="break-words hover:underline"
        >
          {label}
        </Link>
      ) : (
        <span className="break-words">{label}</span>
      )}
    </p>
  )
}

/**
 * Heads what a day eats ready (Rester, Från frysen) or what it makes (Laga),
 * on a day that does both (#341).
 */
function PartLabel({
  icon,
  text,
  className
}: {
  icon: ReactNode
  text: string
  className?: string
}) {
  return (
    <p
      className={cn(
        'flex items-center gap-1 font-medium [&_svg]:size-3.5 [&_svg]:shrink-0',
        className
      )}
    >
      {icon}
      {text}
    </p>
  )
}

/** A footer line that opens a popover with a list, e.g. broken rules. */
function ListPopover({
  label,
  title,
  lines,
  className
}: {
  label: ReactNode
  title: string
  lines: string[]
  className: string
}) {
  return (
    <Popover>
      <PopoverTrigger
        className={cn(
          'inline-flex w-fit max-w-full cursor-pointer items-center gap-1 rounded-sm text-left font-medium text-xs outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50 [&_svg]:size-3.5 [&_svg]:shrink-0',
          className
        )}
      >
        {label}
      </PopoverTrigger>
      <PopoverContent className="grid gap-2">
        <p className="font-medium">{title}</p>
        <ul className="grid list-disc gap-1 pl-5 text-sm">
          {lines.map((line) => (
            <li
              key={line}
              className="break-words"
            >
              {line}
            </li>
          ))}
        </ul>
      </PopoverContent>
    </Popover>
  )
}

/**
 * A confirmed plan's condition as a short footer line (#67). The servings
 * are already in the body, and a special day's tag says enough.
 */
function footerText(event: PlanEvent): string {
  switch (event.kind) {
    case 'limitedTime':
      return translate('planWeeks.condition.maxMinutes', {
        minutes: event.maxMinutes
      })
    // The comment, e.g. "Mormor fyller 80", says more than the tag.
    case 'special':
      return event.note ?? event.tag
    default:
      return eventKindLabel(event.kind)
  }
}

/**
 * On a day without cooking, something it makes that needs cooking (#342), with
 * the ways out for a side: eat it as leftovers, swap it or take it away.
 */
function NeedsCookingLine({
  text,
  side,
  name,
  recipes,
  change
}: {
  /** "Mos behöver lagas (30 min)" */
  text: string
  /** The day's side; none for the main, or one that has gone. */
  side?: PlanDinner['sides'][number]
  name?: string
  recipes: Recipe[]
  /** Given when the day's sides can change. */
  change?: SideChange
}) {
  const { t } = useTranslation()
  const isCooked = (other: SideRef) =>
    !!change?.cooked?.some((c) => sameSide(c, other))
  const others =
    change?.current.filter((s) => !side || !sameSide(s, side)) ?? []
  // Only sides that solve it: they need no cooking, or start as leftovers.
  const swaps = change?.options.filter(
    ({ side: option }) =>
      !change.current.some((s) => sameSide(s, option)) &&
      (option.always || others.every((s) => s.always)) &&
      (!sideNeedsCooking(option, recipes) ||
        (isCooked(option) &&
          option.kind === 'recipe' &&
          recipes.some((r) => r.id === option.recipeId && r.leftoverFriendly)))
  )
  // The other sides are sent without `leftovers`: they keep what they have.
  const set = (replacement: PlanDaySides['sides']) =>
    change?.onChange([
      ...others.map(sideRef),
      ...replacement
    ])
  return (
    <div className="grid gap-1">
      <p className="flex items-start gap-1 font-medium text-amber-700 dark:text-amber-300 [&_svg]:mt-px [&_svg]:size-3.5 [&_svg]:shrink-0">
        <TriangleAlertIcon aria-hidden="true" />
        <span className="min-w-0 break-words">{text}</span>
      </p>
      {change && side ? (
        <div className="flex flex-wrap gap-1 pb-1">
          {isCooked(side) ? (
            <Button
              variant="outline"
              size="xs"
              aria-label={t('planWeeks.needsCooking.eatLeftoversLabel', {
                side: name
              })}
              onClick={() =>
                set([
                  {
                    ...sideRef(side),
                    leftovers: true
                  }
                ])
              }
            >
              {t('planWeeks.menu.eatLeftovers')}
            </Button>
          ) : null}
          {swaps && swaps.length > 0 ? (
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button
                  variant="outline"
                  size="xs"
                  aria-label={t('planWeeks.needsCooking.swapLabel', {
                    side: name
                  })}
                >
                  {t('planWeeks.needsCooking.swap')}
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start">
                {swaps.map((option) => (
                  <DropdownMenuItem
                    key={sideKey(option.side)}
                    onSelect={() =>
                      set([
                        sideRef(option.side)
                      ])
                    }
                  >
                    {option.name}
                  </DropdownMenuItem>
                ))}
              </DropdownMenuContent>
            </DropdownMenu>
          ) : null}
          <Button
            variant="outline"
            size="xs"
            aria-label={t('planWeeks.needsCooking.removeLabel', {
              side: name
            })}
            onClick={() => set([])}
          >
            {t('common.remove')}
          </Button>
        </div>
      ) : null}
    </div>
  )
}

const KIND_ICONS: Record<PlanEventKind, ReactNode> = {
  moreServings: <UsersIcon />,
  limitedTime: <ClockIcon />,
  needLeftovers: <RepeatIcon />,
  special: <SparklesIcon />,
  noCooking: <MicrowaveIcon />,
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
  const { t } = useTranslation()
  const className = cn(
    'inline-flex max-w-full items-center gap-1 rounded-full px-2 py-0.5 text-xs [&_svg]:size-3 [&_svg]:shrink-0',
    // Neutral, so they don't compete with the day's coloured edge; the
    // icon tells the kinds apart.
    'bg-muted text-foreground'
  )
  const label = event.note
    ? t('planWeeks.condition.titleWithNote', {
        title: eventTitle(event),
        note: event.note
      })
    : eventTitle(event)
  const content = (
    <>
      {KIND_ICONS[event.kind]}
      <span className="truncate">
        {/* The footer line already says which day (#71). */}
        {event.kind === 'needLeftovers'
          ? eventKindLabel('needLeftovers')
          : eventSummary(event)}
      </span>
    </>
  )
  return onEdit ? (
    <button
      type="button"
      aria-label={t('planWeeks.condition.change', {
        label
      })}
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
  planId,
  confirmed = false,
  day,
  recipes,
  isToday,
  events,
  onAddEvent,
  onEditEvent,
  onPickRecipe,
  onOpenRecipe,
  highlighted = false,
  dimmed = false,
  leftoversTo = [],
  sourceSides,
  sourceExtra,
  frozenEatenOn,
  names,
  move,
  onReroll,
  onClear,
  onSetSides,
  changeExtra,
  receive = false
}: {
  planId: string
  /** A confirmed plan shows its conditions as footer lines (#67). */
  confirmed?: boolean
  day: PlanDay
  recipes: Recipe[]
  isToday: boolean
  events: PlanEvent[]
  onAddEvent?: () => void
  onEditEvent?: (event: PlanEvent) => void
  onPickRecipe?: () => void
  onOpenRecipe?: (recipeId: string, servings: number) => void
  highlighted?: boolean
  /** A day before today in the calendar (#136). */
  dimmed?: boolean
  /** The days that eat this day's leftovers (#71), and which sides (#341). */
  leftoversTo?: LeftoversTo[]
  /** On a leftovers day, the sides its cooking day has (#341). */
  sourceSides?: SideRef[]
  /**
   * The cooking day's Rester choice, on a day that eats its extra servings
   * (#71): the footer line opens it.
   */
  sourceExtra?: ExtraChange
  /** The later day that eats the box this dinner freezes (#71). */
  frozenEatenOn?: string
  names?: Parameters<typeof candidateRuleLabel>[2]
  /** Set when the day's dinner can be moved to another day. */
  move?: DayMove
  onReroll?: () => void
  /** Takes the day's dinner away. */
  onClear?: () => void
  /** Changes the day's sides (#73); given when the day can change. */
  onSetSides?: (sides: PlanDaySides['sides']) => void
  /** Where the dinner's extra servings can go (#71). */
  changeExtra?: ExtraChange
  /** Whether a dinner being dragged can be dropped here. */
  receive?: boolean
}) {
  const { t } = useTranslation()
  const ref = useRef<HTMLLIElement>(null)
  const { setNodeRef: setDropRef, isOver } = useDroppable({
    id: day.date,
    disabled: !receive
  })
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
  const kind = dayKind(day.dinner, events)
  const noDinner = kind === 'noDinner'
  const leftoversOf = day.dinner?.leftoversOf
  const fromFreezer = day.dinner?.fromFreezer ?? []
  // The freezer packs the dinner uses (#69); a plan cached before has none.
  // Only a confirmed plan shows them: in a draft they're clutter.
  const packs = confirmed ? (day.dinner?.packs ?? []) : []
  const leftovers = events.find((e) => e.kind === 'needLeftovers')
  const freezerRecipes = [
    ...new Set(fromFreezer.map((portion) => portion.recipeId))
  ]
  // The planner found no recipe for the day (#63).
  const flagged = kind === 'empty' && !!day.noSuitableOption
  const dayLabel = t('planWeeks.dayLabel', {
    weekday: weekdayShort(day.date),
    day: formatDay(day.date)
  })
  // A plan cached before #67 has no broken rules yet.
  const brokenRules = day.brokenRules ?? []
  // The dinner's sides (#73). On a day that eats leftovers or ready-made
  // meals, those it makes itself are listed apart (#341).
  const sides = day.dinner?.sides ?? []
  const eatsReady = !!leftoversOf || fromFreezer.length > 0
  const madeSides = eatsReady ? sides.filter((side) => !side.leftovers) : []
  const withMain = sides.filter((side) => !madeSides.includes(side))
  // Of those, the ones to cook and the ones only put together, as the backend
  // says (#407). An answer without the field gets no label, never a guess.
  const cookedSides = madeSides.filter((side) => side.needsCooking === true)
  const preparedSides = madeSides.filter((side) => side.needsCooking === false)
  const unlabelledSides = madeSides.filter(
    (side) => side.needsCooking === undefined
  )
  const ingredients = names?.ingredients ?? []
  const nameOf = (option: SideRef) =>
    sideName(option, ingredients, recipes) ?? t('planWeeks.unknownSide')
  const sideOptions = recipe?.sides.flatMap((option) =>
    option.kind === 'ingredient' ||
    recipes.some((r) => r.id === option.recipeId && r.isSide)
      ? [
          {
            side: option,
            name: nameOf(option)
          }
        ]
      : []
  )
  const changeSide =
    onSetSides && sideOptions && sideOptions.length > 0
      ? {
          options: sideOptions,
          current: sides,
          cooked: leftoversOf ? (sourceSides ?? []) : undefined,
          onChange: onSetSides
        }
      : undefined
  // The picker (#65) fills an empty day, or replaces the dinner of a day
  // that cooks its own recipe (#67) or that the planner filled. Days a
  // condition decides change through their condition.
  const emptyDay = kind === 'empty'
  const pick = onPickRecipe && dayAllows(kind).pick ? onPickRecipe : undefined
  const addEvent = noDinner ? undefined : onAddEvent
  // A confirmed plan's conditions are edited from the menu (#67).
  const editEvents =
    confirmed && onEditEvent && events.length > 0
      ? {
          events: sortEvents(events),
          onEdit: onEditEvent
        }
      : undefined
  // The Rester condition is edited from its footer line.
  const chips = events.filter((e) => e.kind !== 'needLeftovers')
  // On a confirmed plan a special day's comment replaces its tag in the
  // footer, so it isn't repeated as a note.
  const notes = events.flatMap((e) =>
    e.note && !(confirmed && e.kind === 'special')
      ? [
          e.note
        ]
      : []
  )

  // The day's state, as the colour of its left edge (#67): amber for broken
  // rules (a warning, not blocking), violet for no suitable recipe (only
  // information), sky for leftovers.
  const state = noDinner
    ? 'none'
    : brokenRules.length > 0
      ? 'broken'
      : flagged
        ? 'flagged'
        : leftovers ||
            leftoversOf ||
            fromFreezer.length > 0 ||
            leftoversTo.length > 0
          ? 'leftovers'
          : 'normal'
  const edge = {
    none: 'bg-muted-foreground/20',
    broken: 'bg-amber-500',
    flagged: 'bg-violet-500',
    leftovers: 'bg-sky-500',
    normal: 'bg-muted-foreground/30'
  }[state]
  const leftoversText = 'text-sky-700 dark:text-sky-300'
  const leftoversLine =
    'flex w-fit items-start gap-1 text-left [&_svg]:mt-px [&_svg]:size-3.5 [&_svg]:shrink-0'
  const lineButton =
    'cursor-pointer rounded-sm outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50'

  // When a side is what takes too long, the day says which: one a leftovers or
  // freezer day makes itself (#341), or one cooked with the main (#362).
  const sideRules = brokenRules.filter((rule) => 'side' in rule && rule.side)
  // A day without cooking says what needs it, and how to solve it (#342).
  const cookingLines = brokenRules.flatMap((rule) =>
    rule.rule === 'noCooking' ? needsCookingLines(rule, recipes) : []
  )
  const shownRules = sideRules.length + (cookingLines.length > 0 ? 1 : 0)
  const nothingWithoutCooking =
    day.noSuitableOption?.reasons.some((r) => r.rule === 'noCooking') ?? false
  // The days that eat the same sides from here share a line.
  const leftoversToLines = new Map<string, string[]>()
  for (const { date, sides: eaten } of leftoversTo) {
    const sideNames = joinSwedish(eaten.map(nameOf))
    leftoversToLines.set(sideNames, [
      ...(leftoversToLines.get(sideNames) ?? []),
      shortDay(date)
    ])
  }

  const footer = [
    ...cookingLines.map(({ sideId, text }) => {
      const side = sides.find(
        (s) => s.kind === 'recipe' && s.recipeId === sideId
      )
      return (
        <NeedsCookingLine
          key={`needs-cooking-${sideId ?? 'main'}`}
          text={text}
          side={side}
          name={side && nameOf(side)}
          recipes={recipes}
          change={changeSide}
        />
      )
    }),
    ...sideRules.map((rule) => (
      <p
        key="side-time"
        className="flex items-start gap-1 font-medium text-amber-700 dark:text-amber-300 [&_svg]:mt-px [&_svg]:size-3.5 [&_svg]:shrink-0"
      >
        <TriangleAlertIcon aria-hidden="true" />
        <span className="min-w-0 break-words">
          {candidateRuleLabel(rule, day.date, names)}
        </span>
      </p>
    )),
    brokenRules.length > shownRules ? (
      <ListPopover
        key="broken"
        className="text-amber-700 dark:text-amber-300"
        label={
          <>
            <TriangleAlertIcon aria-hidden="true" />
            {t('planWeeks.day.brokenRules', {
              count: brokenRules.length
            })}
          </>
        }
        title={t('planWeeks.day.brokenRulesTitle')}
        lines={brokenRules.map((rule) =>
          candidateRuleLabel(rule, day.date, names)
        )}
      />
    ) : null,
    // The day itself says that nothing could be eaten without cooking.
    flagged &&
    day.noSuitableOption &&
    !(nothingWithoutCooking && day.noSuitableOption.reasons.length === 1) ? (
      <ListPopover
        key="why"
        className="text-violet-700 dark:text-violet-300"
        label={t('planWeeks.day.why')}
        title={t('planWeeks.day.whyTitle')}
        lines={noSuitableOptionLines(day.noSuitableOption, day.date, names)}
      />
    ) : null,
    // Where a leftovers day's food comes from, and where a cooking day's
    // extra servings go (#71). A line opens what changes it: the Rester
    // condition, or the cooking day's Rester choice.
    leftovers?.kind === 'needLeftovers' ? (
      (() => {
        const text =
          leftovers.source.from === 'day'
            ? t('planWeeks.day.leftoversFrom', {
                day: shortDay(leftovers.source.date)
              })
            : t('planWeeks.day.fromFreezer')
        return onEditEvent && !confirmed ? (
          <button
            key="leftovers"
            type="button"
            aria-label={t('planWeeks.condition.change', {
              label: t('planWeeks.condition.kindWithSummary', {
                kind: eventKindLabel('needLeftovers'),
                summary: text
              })
            })}
            onClick={() => onEditEvent(leftovers)}
            className={cn(leftoversLine, leftoversText, lineButton)}
          >
            <RepeatIcon aria-hidden="true" />
            {text}
          </button>
        ) : (
          <p
            key="leftovers"
            className={cn(leftoversLine, leftoversText)}
          >
            <RepeatIcon aria-hidden="true" />
            {text}
          </p>
        )
      })()
    ) : kind === 'plannerFreezer' ? (
      // The planner found no recipe that fits, so it uses ready-made meals
      // (#240). No condition, so nothing to open.
      <p
        key="from-freezer"
        className={cn(leftoversLine, leftoversText)}
      >
        <RepeatIcon aria-hidden="true" />
        {t('planWeeks.day.fromFreezer')}
      </p>
    ) : leftoversOf ? (
      <ExtraLine
        key="leftovers"
        change={sourceExtra}
        className={cn(leftoversLine, leftoversText)}
        icon={<RepeatIcon aria-hidden="true" />}
        text={t('planWeeks.day.leftoversFrom', {
          day: shortDay(leftoversOf)
        })}
      />
    ) : null,
    day.dinner?.extra?.use === 'freezer' ? (
      <ExtraLine
        key="to-freezer"
        change={changeExtra}
        className={cn(leftoversLine, FROZEN_TEXT)}
        icon={<FrozenIcon />}
        text={
          frozenEatenOn
            ? t('planWeeks.day.toFreezerEatenOn', {
                servings: day.dinner.extra.servings,
                day: shortDay(frozenEatenOn)
              })
            : t('planWeeks.day.toFreezer', {
                servings: day.dinner.extra.servings
              })
        }
      />
    ) : null,
    ...[
      ...leftoversToLines
    ].map(([sideNames, dates]) => {
      const days = dates.join(', ')
      return (
        <ExtraLine
          key={`leftovers-to-${sideNames}`}
          change={changeExtra}
          className={cn(leftoversLine, leftoversText)}
          icon={<RepeatIcon aria-hidden="true" />}
          text={
            sideNames
              ? t('planWeeks.day.leftoversToWith', {
                  days,
                  sides: sideNames
                })
              : t('planWeeks.day.leftoversTo', {
                  days
                })
          }
        />
      )
    }),
    // A confirmed plan's conditions, as information. Ingen middag already
    // says so in the body, and leftovers have their own line.
    ...(confirmed
      ? chips
          .filter((event) => event.kind !== 'noDinner')
          .map((event) => (
            <p
              key={event.id}
              className="flex items-center gap-1 text-muted-foreground [&_svg]:size-3.5 [&_svg]:shrink-0"
            >
              {KIND_ICONS[event.kind]}
              <span className="break-words">{footerText(event)}</span>
            </p>
          ))
      : []),
    ...notes.map((note) => (
      <p
        key={`note-${note}`}
        className="break-words text-muted-foreground italic"
      >
        {note}
      </p>
    ))
  ].filter(Boolean)

  const sideLines = (list: PlanDinner['sides']) =>
    list.map((side) => (
      <SideLine
        key={sideKey(side)}
        name={nameOf(side)}
        always={side.always}
        onOpen={
          side.kind === 'recipe' && recipes.some((r) => r.id === side.recipeId)
            ? onOpenRecipe
              ? // The servings the day makes or eats of the side (#338, #341).
                () => onOpenRecipe(side.recipeId, side.servings)
              : side.recipeId
            : undefined
        }
      />
    ))

  return (
    <li
      ref={(node) => {
        ref.current = node
        setDropRef(node)
      }}
      aria-current={highlighted ? 'date' : undefined}
      className={cn(
        'relative flex flex-col md:min-h-28 overflow-hidden rounded-lg border bg-card text-xs transition-colors',
        isToday && 'border-primary ring-1 ring-primary',
        dimmed && 'opacity-50',
        noDinner && 'bg-muted/50',
        highlighted && 'border-primary bg-primary/10 ring-2 ring-primary',
        receive && 'border-primary/60 border-dashed',
        receive && isOver && 'border-primary bg-accent'
      )}
    >
      <span
        aria-hidden="true"
        className={cn('absolute inset-y-0 left-0 w-1', edge)}
      />
      <div className="grid gap-1 border-b py-1 pr-2 pl-3">
        <div className="flex min-h-6 items-center gap-1">
          {move ? <DragGrip date={day.date} /> : null}
          <span className="truncate text-muted-foreground">{dayLabel}</span>
          {isToday ? (
            <span className="font-medium text-primary">
              {t('planWeeks.day.today')}
            </span>
          ) : null}
          <span className="flex-1" />
          {onReroll ||
          onClear ||
          pick ||
          move ||
          addEvent ||
          editEvents ||
          changeSide ||
          changeExtra ? (
            <DayMenu
              editEvents={editEvents}
              changeSide={changeSide}
              changeExtra={changeExtra}
              planId={planId}
              date={day.date}
              current={day.dinner?.recipeId ?? undefined}
              fromFreezer={fromFreezer.length > 0}
              recipes={recipes}
              move={move}
              onReroll={onReroll}
              onClear={onClear}
              onPickRecipe={pick}
              onAddEvent={addEvent}
            />
          ) : null}
        </div>
      </div>
      <div className="flex min-w-0 flex-1 flex-col justify-between gap-2 py-2 pr-2 pl-3">
        <div className="flex min-w-0 flex-col gap-0.5">
          {noDinner ? (
            <p className="text-muted-foreground text-sm">
              {t('planWeeks.day.noDinner')}
            </p>
          ) : day.dinner === null ? (
            <>
              <p
                className={cn(
                  'text-sm',
                  flagged
                    ? 'font-medium text-violet-700 dark:text-violet-300'
                    : 'text-muted-foreground italic'
                )}
              >
                {flagged
                  ? nothingWithoutCooking
                    ? t('plan.slotRules.noCooking')
                    : t('planWeeks.day.noSuitableRecipe')
                  : leftovers?.kind !== 'needLeftovers'
                    ? t('planWeeks.day.noSuggestion')
                    : leftovers.source.from === 'freezer'
                      ? t('planWeeks.day.freezerMealsGone')
                      : t('planWeeks.day.noLeftoversFrom', {
                          day: dayName(leftovers.source.date)
                        })}
              </p>
              {pick && emptyDay ? (
                <Button
                  variant="outline"
                  size="xs"
                  className={cn(
                    'mt-1 w-fit max-w-full',
                    flagged &&
                      'border-violet-500/60 text-violet-700 hover:bg-violet-500/10 hover:text-violet-800 dark:text-violet-300 dark:hover:text-violet-200'
                  )}
                  aria-label={t('planWeeks.pickRecipeOn', {
                    day: dayLabel
                  })}
                  onClick={pick}
                >
                  <PlusIcon />
                  {t('planWeeks.pickRecipe')}
                </Button>
              ) : null}
            </>
          ) : (
            <>
              {madeSides.length > 0 ? (
                <PartLabel
                  icon={<RepeatIcon aria-hidden="true" />}
                  text={t(
                    leftoversOf
                      ? 'planWeeks.day.partLeftovers'
                      : 'planWeeks.day.partFreezer'
                  )}
                  className={leftoversText}
                />
              ) : null}
              {fromFreezer.length > 0 ? (
                <p className="break-words font-medium text-sm leading-snug">
                  {freezerRecipes.map((id, index) => {
                    const meal = recipes.find((r) => r.id === id)
                    return (
                      <span key={id}>
                        {index > 0 ? ' + ' : null}
                        {meal ? (
                          <RecipeName
                            recipe={meal}
                            onOpen={
                              onOpenRecipe
                                ? () =>
                                    onOpenRecipe(
                                      meal.id,
                                      fromFreezer
                                        .filter((p) => p.recipeId === meal.id)
                                        .reduce((sum, p) => sum + p.servings, 0)
                                    )
                                : undefined
                            }
                          />
                        ) : (
                          (fromFreezer.find((p) => p.recipeId === id)
                            ?.recipeName ?? t('planWeeks.removedRecipe'))
                        )}
                      </span>
                    )
                  })}
                </p>
              ) : recipe ? (
                <p className="break-words font-medium text-sm leading-snug">
                  <RecipeName
                    recipe={recipe}
                    onOpen={
                      onOpenRecipe
                        ? () =>
                            onOpenRecipe(recipe.id, day.dinner?.servings ?? 0)
                        : undefined
                    }
                  />
                </p>
              ) : (
                <p className="text-muted-foreground text-sm">
                  {day.dinner?.recipeName || t('planWeeks.removedRecipe')}
                </p>
              )}
              {sideLines(withMain)}
              {cookedSides.length > 0 ? (
                <>
                  <PartLabel
                    icon={<CookingPotIcon aria-hidden="true" />}
                    text={t('planWeeks.day.partMake')}
                    className="mt-1"
                  />
                  {sideLines(cookedSides)}
                </>
              ) : null}
              {preparedSides.length > 0 ? (
                <>
                  <PartLabel
                    icon={<HandPlatterIcon aria-hidden="true" />}
                    text={t('planWeeks.day.partPrepare')}
                    className="mt-1"
                  />
                  {sideLines(preparedSides)}
                </>
              ) : null}
              {sideLines(unlabelledSides)}
              <p className="text-muted-foreground">
                {recipe && !eatsReady
                  ? t('planWeeks.day.servingsAndMinutes', {
                      servings: day.dinner.servings,
                      time: cookingTime(longestMinutes(recipe, sides, recipes))
                    })
                  : t('planWeeks.day.servings', {
                      servings: day.dinner.servings
                    })}
              </p>
            </>
          )}
        </div>
        {/* The bottom of the body, kept apart from the dinner: the packs
            it uses from the freezer (#69, confirmed plans only), then the
            conditions. In a draft
            the conditions are chips to click; in a confirmed plan they're
            lines in the footer, edited from the menu. */}
        {packs.length > 0 || (!confirmed && chips.length > 0) ? (
          <div className="flex flex-col gap-1">
            {packs.length > 0 ? (
              <ListPopover
                className={cn('font-normal', FROZEN_TEXT)}
                label={
                  <>
                    <FrozenIcon />
                    {packsSummary(packs.length)}
                  </>
                }
                title={t('planWeeks.day.packsTitle')}
                lines={plannedPackLines(packs, names?.ingredients, {
                  activeDay: confirmed
                })}
              />
            ) : null}
            {!confirmed && chips.length > 0 ? (
              <div className="flex flex-wrap items-center gap-1">
                {chips.map((event) => (
                  <EventChip
                    key={event.id}
                    event={event}
                    onEdit={onEditEvent}
                  />
                ))}
              </div>
            ) : null}
          </div>
        ) : null}
      </div>
      {footer.length > 0 ? (
        <div className="grid gap-0.5 border-t py-1.5 pr-2 pl-3">{footer}</div>
      ) : null}
    </li>
  )
}
