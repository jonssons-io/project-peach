import { useQuery } from '@tanstack/react-query'
import { Link, useSearch } from '@tanstack/react-router'
import type { ParseKeys } from 'i18next'
import {
  CalendarDaysIcon,
  CalendarIcon,
  CalendarRangeIcon,
  CheckIcon,
  EllipsisVerticalIcon,
  ListIcon,
  PlusIcon,
  ShoppingCartIcon,
  Trash2Icon
} from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { DroppedChangesNotice } from '@/api/DroppedChangesNotice'
import { ConfirmDialog } from '@/components/dialog/ConfirmDialog'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger
} from '@/components/ui/dropdown-menu'
import { freezerMealsQueryOptions } from '@/features/freezer/meals-api'
import {
  ingredientsQueryOptions,
  proteinFamiliesQueryOptions
} from '@/features/ingredients/api'
import { type Recipe, recipesQueryOptions } from '@/features/recipes/api'
import {
  clearScope,
  currentPlansQueryOptions,
  keepsHandAdded,
  type Plan,
  type PlanDaySides,
  type StartPlanBody
} from './api'
import { CalendarView } from './CalendarView'
import { DaysWeeks } from './DaysWeeks'
import {
  addDays,
  eventsPeriodOf,
  formatDay,
  formatPeriod,
  formatWeekdayAndDay,
  fromToday,
  periodLength,
  startOfWeek,
  today,
  weekdayShort
} from './dates'
import { plannedDaysQueryOptions } from './days-api'
import { EventDrawer, type EventTarget } from './EventDrawer'
import { type PlanEditState, usePlanEdit } from './edits'
import { eventsQueryOptions } from './events-api'
import { FRIDGE_DAYS } from './leftovers'
import { mergeNote } from './merge-note'
import { handAddedIn, mergePlans, overlapOf } from './overlap'
import { PlanWeeks } from './PlanWeeks'
import { RecipeDrawer, type RecipeDrawerTarget } from './RecipeDrawer'
import { Segmented } from './Segmented'
import { SlotPickerDrawer } from './SlotPickerDrawer'
import { StartPlanDrawer } from './StartPlanDrawer'
import { UnusedBoughtAlert } from './UnusedBoughtAlert'

/** The plan page's two views: the plan week by week, or a month at a time. */
type PlanView = 'list' | 'calendar'

/** The period stays set while the drawer animates closed. */
type DrawerState = {
  open: boolean
  period?: StartPlanBody
}

/**
 * The planner: the draft being worked on, then the confirmed plan, or a
 * prompt to start one. A new plan can be made while one is confirmed, and
 * confirming it merges it into the confirmed plan (#85).
 */
export function PlanPage() {
  const { t } = useTranslation()
  const plans = useQuery(currentPlansQueryOptions())
  const recipes = useQuery(recipesQueryOptions())
  const [drawer, setDrawer] = useState<DrawerState>({
    open: false
  })
  // Until a choice is made, a draft opens in the list, where it's confirmed;
  // otherwise the calendar (#136).
  const [chosenView, setChosenView] = useState<PlanView>()
  // With a draft and a confirmed plan, one is shown at a time (#136).
  const [chosenPlan, setChosenPlan] = useState<Plan['status']>()

  const confirmed = plans.data?.active ?? null
  // Clearing all planned dinners from today on (#139).
  const clearAll = usePlanEdit()
  const [clearingOpen, setClearing] = useState(false)
  const clearing = plans.data
    ? clearScope(plans.data, today())
    : {
        confirmed: null,
        draft: null
      }
  // The draft is what the household is working on, so it comes first.
  const shown = [
    plans.data?.draft,
    confirmed
  ].filter((plan) => !!plan)

  // A calendar entry links to its day (#83): mark it in the plan covering it.
  const { day } = useSearch({
    from: '/_authenticated/'
  })
  const dayPlan = day
    ? shown.find((p) => p.firstDay <= day && day <= p.lastDay)
    : undefined
  // A calendar link goes to the plan view, which marks the day.
  const view: PlanView =
    chosenView ?? (day || plans.data?.draft ? 'list' : 'calendar')
  // The suggested plan first, as it is what is being worked on, unless a day
  // link points into the confirmed one.
  const planStatus: Plan['status'] =
    chosenPlan && shown.some((p) => p.status === chosenPlan)
      ? chosenPlan
      : (dayPlan?.status ?? (plans.data?.draft ? 'draft' : 'active'))
  const visible = shown.filter((p) => p.status === planStatus)

  return (
    <section className="grid gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="flex items-center gap-2 font-semibold text-2xl">
          <CalendarDaysIcon className="size-6" />
          {t('planPage.title')}
        </h1>
        <div className="flex flex-wrap items-center gap-3">
          {/* A new plan can be made while one is confirmed (#85). With a
            draft, its own Ändra period button changes it instead. */}
          {!plans.data?.draft && recipes.isSuccess ? (
            <Button
              onClick={() =>
                setDrawer({
                  open: true
                })
              }
            >
              <PlusIcon />
              {t('planPage.newPlan')}
            </Button>
          ) : null}
          {plans.isSuccess && recipes.isSuccess ? (
            <Segmented
              legend={t('planCalendar.viewLabel')}
              value={view}
              onChange={setChosenView}
              options={[
                {
                  value: 'list',
                  label: t('planCalendar.viewList'),
                  icon: <ListIcon />
                },
                {
                  value: 'calendar',
                  label: t('planCalendar.viewCalendar'),
                  icon: <CalendarIcon />
                }
              ]}
            />
          ) : null}
          {plans.data && (clearing.confirmed || clearing.draft) ? (
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button
                  variant="outline"
                  size="icon"
                  aria-label={t('planPage.clearAll.menuLabel')}
                >
                  <EllipsisVerticalIcon />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem
                  onSelect={() => {
                    clearAll.reset()
                    setClearing(true)
                  }}
                  className="text-destructive focus:text-destructive [&_svg]:text-destructive"
                >
                  <Trash2Icon />
                  {t('planPage.clearAll.menuItem')}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          ) : null}
        </div>
      </div>

      {/* A plan edit that failed after its drawer was closed, or after a
          reload, and queued shopping changes that were dropped (#334). */}
      <DroppedChangesNotice />

      {day && plans.data && !dayPlan && view === 'list' ? (
        <p
          role="status"
          className="rounded-lg border bg-muted p-3 text-sm"
        >
          {t('planPage.dayNotInPlan', {
            day: formatDay(day)
          })}
        </p>
      ) : null}

      {plans.isPending || recipes.isPending ? (
        <p className="text-muted-foreground">{t('planPage.loading')}</p>
      ) : plans.isError || recipes.isError ? (
        <div
          role="alert"
          className="grid justify-items-start gap-3"
        >
          <p>{t('planPage.loadFailed')}</p>
          <Button
            variant="outline"
            onClick={() => {
              void plans.refetch()
              void recipes.refetch()
            }}
          >
            {t('common.retry')}
          </Button>
        </div>
      ) : view === 'calendar' ? (
        <>
          {plans.data.draft ? (
            <div
              role="status"
              className="flex flex-wrap items-center justify-between gap-3 rounded-lg border bg-muted p-3 text-sm"
            >
              <p>{t('planCalendar.draftNote')}</p>
              <Button
                variant="outline"
                size="sm"
                onClick={() => setChosenView('list')}
              >
                {t('planCalendar.showDraft')}
              </Button>
            </div>
          ) : null}
          <CalendarView recipes={recipes.data} />
        </>
      ) : shown.length > 0 ? (
        <>
          {shown.length > 1 ? (
            <div>
              <Segmented
                legend={t('planCalendar.planLabel')}
                value={planStatus}
                onChange={setChosenPlan}
                options={[
                  {
                    value: 'draft',
                    label: t('planPage.plan.statusDraft')
                  },
                  {
                    value: 'active',
                    label: t('planPage.plan.statusConfirmed')
                  }
                ]}
              />
            </div>
          ) : null}
          {visible.map((plan) => (
            <PlanView
              key={plan.id}
              plan={plan}
              confirmed={confirmed}
              keepLaterDinners={plan.keepLaterDinners ?? true}
              recipes={recipes.data}
              onChangePeriod={() =>
                setDrawer({
                  open: true,
                  period: {
                    firstDay: plan.firstDay,
                    lastDay: plan.lastDay,
                    keepLaterDinners: plan.keepLaterDinners ?? true,
                    keepHandAddedDinners: keepsHandAdded(plan)
                  }
                })
              }
            >
              <PlanDays
                plan={plan}
                recipes={recipes.data}
                highlightDay={dayPlan?.id === plan.id ? day : undefined}
              />
            </PlanView>
          ))}
        </>
      ) : (
        // Without a plan the list shows the next two weeks, as day cards
        // like a plan's, so dinners can still be added by hand (#136).
        <>
          {recipes.data.every((recipe) => recipe.isSide) ? (
            <p className="text-muted-foreground text-sm">
              {t('planPage.empty.noMainCourses')}
            </p>
          ) : null}
          <DaysWeeks
            from={today()}
            to={addDays(startOfWeek(today()), 13)}
            recipes={recipes.data}
            emptyText={t('planCalendar.emptyWeeks')}
          />
        </>
      )}

      <ConfirmDialog
        open={clearingOpen}
        onOpenChange={setClearing}
        title={t('planPage.clearAll.title')}
        description={t('planPage.clearAll.description')}
        confirmLabel={t('planPage.clearAll.confirm')}
        pendingLabel={t('planPage.clearAll.pending')}
        destructive
        pending={clearAll.state.status === 'pending'}
        error={
          clearAll.state.status === 'failed'
            ? t('planPage.errors.clearAll')
            : undefined
        }
        onConfirm={async () => {
          if (
            await clearAll.run({
              kind: 'clearAll'
            })
          )
            setClearing(false)
        }}
      >
        <ul className="list-disc pl-5 text-sm">
          {clearing.confirmed ? (
            <li>
              {t('planPage.clearAll.confirmedDays', {
                count: clearing.confirmed.count,
                period: formatPeriod(
                  clearing.confirmed.firstDay,
                  clearing.confirmed.lastDay
                )
              })}
            </li>
          ) : null}
          {clearing.draft ? (
            <li>
              {t('planPage.clearAll.draft', {
                period: formatPeriod(
                  fromToday(clearing.draft.firstDay, today()),
                  clearing.draft.lastDay
                )
              })}
            </li>
          ) : null}
        </ul>
      </ConfirmDialog>

      {/* After a change that leaves bought ingredients unused (#81). */}
      {recipes.isSuccess ? <UnusedBoughtAlert recipes={recipes.data} /> : null}

      <StartPlanDrawer
        open={drawer.open}
        period={drawer.period}
        confirmed={confirmed}
        onStarted={() => {
          // Straight into the proposal (#136).
          setChosenView('list')
          setChosenPlan('draft')
        }}
        onOpenChange={(open) =>
          setDrawer((current) => ({
            ...current,
            open
          }))
        }
      />
    </section>
  )
}

/** The plan's days with their events, which can be added and changed. */
/** What the plan view says about its latest edit, when it failed. */
function editErrorKey(state: PlanEditState, plan: Plan): ParseKeys | undefined {
  if (state.status !== 'failed') return undefined
  const { edit, problem } = state
  switch (edit.kind) {
    case 'swap':
      return problem === 'needsCooking'
        ? 'planPage.errors.swapNeedsCooking'
        : 'planPage.errors.swap'
    case 'reroll':
      if (problem !== 'noPassingRecipe') return 'planPage.errors.reroll'
      return plan.days.some(
        (d) => d.date === edit.date && d.dinner?.fromFreezer.length
      )
        ? 'planPage.errors.rerollNoFreezer'
        : 'planPage.errors.rerollNoRecipe'
    case 'extra':
      return problem === 'plannedMealReserved'
        ? 'planPage.errors.extraReserved'
        : 'planPage.errors.extra'
    case 'clear':
      return 'planPage.errors.clear'
    case 'side':
      return 'planPage.errors.side'
    default:
      return undefined
  }
}

function PlanDays({
  plan,
  recipes,
  highlightDay
}: {
  plan: Plan
  recipes: Recipe[]
  /** YYYY-MM-DD: a day to mark, from a calendar link (#83). */
  highlightDay?: string
}) {
  const { t } = useTranslation()
  const period = eventsPeriodOf(plan)
  const events = useQuery(eventsQueryOptions(period.from, period.to))
  // For the empty-slot picker (#65): each recipe's protein, and the
  // proteins that left a day empty.
  const ingredients = useQuery(ingredientsQueryOptions())
  const proteinFamilies = useQuery(proteinFamiliesQueryOptions())
  // The boxes the plans will freeze, and the days that eat them (#71).
  const meals = useQuery(freezerMealsQueryOptions())
  const [drawer, setDrawer] = useState<{
    open: boolean
    target?: EventTarget
  }>({
    open: false
  })
  const openDrawer = (target: EventTarget) =>
    setDrawer({
      open: true,
      target
    })
  // The empty-slot picker (#65); the date stays while it animates closed.
  const [picker, setPicker] = useState<{
    open: boolean
    date?: string
  }>({
    open: false
  })

  // A recipe from a day, read in a drawer (#67).
  const [recipeDrawer, setRecipeDrawer] = useState<{
    open: boolean
    target?: RecipeDrawerTarget
  }>({
    open: false
  })

  // Plan editing (#67), on the draft and the active plan alike. A new edit
  // replaces the last one's failure.
  const edit = usePlanEdit()
  const onSwap = (from: string, to: string) =>
    edit.run({
      kind: 'swap',
      planId: plan.id,
      from,
      to
    })
  const onReroll = (date: string) =>
    edit.run({
      kind: 'reroll',
      planId: plan.id,
      date
    })
  const onSetSides = (date: string, sides: PlanDaySides['sides']) =>
    edit.run({
      kind: 'side',
      planId: plan.id,
      date,
      sides
    })
  const editError = editErrorKey(edit.state, plan)
  // A Rester day can eat from a day before the plan, e.g. a dinner added by
  // hand (#341). Its sides say what can be eaten as leftovers.
  const sourceDays = useQuery({
    ...plannedDaysQueryOptions(
      addDays(plan.firstDay, -FRIDGE_DAYS),
      addDays(plan.firstDay, -1)
    ),
    enabled: plan.days.some(
      ({ dinner }) => dinner?.leftoversOf && dinner.leftoversOf < plan.firstDay
    )
  })

  return (
    <>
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
      {editError ? (
        <p
          role="alert"
          className="text-destructive text-sm"
        >
          {t(editError)}
        </p>
      ) : null}
      <PlanWeeks
        plan={plan}
        onSwap={onSwap}
        onReroll={onReroll}
        onClear={(date) =>
          edit.run({
            kind: 'clear',
            planId: plan.id,
            date
          })
        }
        onSetSides={onSetSides}
        sourceDays={sourceDays.data}
        onSetExtra={(date, extra) =>
          edit.run({
            kind: 'extra',
            planId: plan.id,
            date,
            extra
          })
        }
        busy={edit.state.status === 'pending'}
        ingredients={ingredients.data}
        proteinFamilies={proteinFamilies.data}
        recipes={recipes}
        today={today()}
        highlightDay={highlightDay}
        events={events.data}
        plannedMeals={(meals.data ?? [])
          .flatMap((group) => group.meals)
          .filter((meal) => meal.plannedFrom !== null)}
        // Events can be added once they are loaded, so a day's other events
        // are known.
        onAddEvent={
          events.isSuccess
            ? (date) =>
                openDrawer({
                  date
                })
            : undefined
        }
        onEditEvent={(event) =>
          openDrawer({
            date: event.date,
            event
          })
        }
        onOpenRecipe={(recipeId, date, servings) =>
          setRecipeDrawer({
            open: true,
            target: {
              recipeId,
              servings,
              // A side opened from its dinner (#73) says so.
              description: recipes.find((r) => r.id === recipeId)?.isSide
                ? t('planPage.recipeDrawer.sideDescription', {
                    day: formatWeekdayAndDay(date)
                  })
                : t('planWeeks.dayLabel', {
                    weekday: weekdayShort(date),
                    day: formatDay(date)
                  })
            }
          })
        }
        onPickRecipe={(date) =>
          setPicker({
            open: true,
            date
          })
        }
      />
      <EventDrawer
        open={drawer.open}
        target={drawer.target}
        events={events.data ?? []}
        days={plan.days}
        recipes={recipes}
        onOpenChange={(open) =>
          setDrawer((current) => ({
            ...current,
            open
          }))
        }
      />
      <RecipeDrawer
        open={recipeDrawer.open}
        target={recipeDrawer.target}
        onOpenChange={(open) =>
          setRecipeDrawer((current) => ({
            ...current,
            open
          }))
        }
      />
      <SlotPickerDrawer
        open={picker.open}
        date={picker.date}
        plan={plan}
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

function PlanView({
  plan,
  confirmed,
  keepLaterDinners,
  recipes,
  onChangePeriod,
  children
}: {
  plan: Plan
  /** The confirmed plan, which confirming a draft merges into (#85). */
  confirmed: Plan | null
  /** For a draft: whether confirming keeps the confirmed later dinners. */
  keepLaterDinners: boolean
  recipes: Recipe[]
  onChangePeriod: () => void
  children: ReactNode
}) {
  const { t } = useTranslation()
  const confirm = usePlanEdit()
  const discard = usePlanEdit()
  const confirmPlan = () =>
    confirm.run({
      kind: 'confirm',
      planId: plan.id
    })
  const [discarding, setDiscarding] = useState(false)
  const [confirmingOverlap, setConfirmingOverlap] = useState(false)
  const isDraft = plan.status === 'draft'
  // Confirming replaces the dinners added by hand inside the period (#136).
  const planned = useQuery({
    ...plannedDaysQueryOptions(plan.firstDay, plan.lastDay),
    enabled: isDraft && periodLength(plan.firstDay, plan.lastDay) <= 100
  })
  const handAdded =
    isDraft && !keepsHandAdded(plan)
      ? handAddedIn(planned.data ?? [], plan, confirmed, today())
      : []
  // Confirming a draft merges it into the confirmed plan: it replaces the
  // confirmed dinners in its period, and the later ones unless they're kept.
  // That asks first and lists those days (#85).
  const overlap =
    isDraft && confirmed
      ? overlapOf(plan, confirmed)
      : {
          overwritten: [],
          later: []
        }
  const removedLater = keepLaterDinners ? [] : overlap.later
  const removedCount =
    overlap.overwritten.length + removedLater.length + handAdded.length
  const merged =
    isDraft && confirmed ? mergePlans(confirmed, plan, keepLaterDinners) : null
  // Texts count from today; earlier days of a running plan don't matter.
  const daysLeft = plan.days.filter((day) => day.date >= today()).length
  // A past day whose recipe was deleted has no recipe id, only its name.
  const recipeName = (id: string | null, name?: string) =>
    recipes.find((recipe) => recipe.id === id)?.name ??
    name ??
    t('planPage.unknownRecipe')

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="grid gap-1">
          <p className="flex flex-wrap items-center gap-2 font-medium text-lg">
            {formatPeriod(fromToday(plan.firstDay, today()), plan.lastDay)}
            <span
              className={
                isDraft
                  ? 'rounded-full bg-muted px-2 py-0.5 font-normal text-muted-foreground text-xs'
                  : 'rounded-full bg-primary px-2 py-0.5 font-normal text-primary-foreground text-xs'
              }
            >
              {isDraft
                ? t('planPage.plan.statusDraft')
                : t('planPage.plan.statusConfirmed')}
            </span>
          </p>
          <p className="text-muted-foreground text-sm">
            {isDraft
              ? t('planPage.plan.draftHint')
              : plan.firstDay < today()
                ? t('planPage.plan.daysLeft', {
                    count: daysLeft
                  })
                : t('planPage.plan.days', {
                    count: daysLeft
                  })}
          </p>
          {merged ? (
            <p className="text-amber-900 text-sm dark:text-amber-200">
              {mergeNote(merged, overlap.overwritten, removedLater, today())}
            </p>
          ) : null}
          {handAdded.length > 0 ? (
            <p className="text-amber-900 text-sm dark:text-amber-200">
              {t('plan.mergeNote.handAdded', {
                count: handAdded.length
              })}
            </p>
          ) : null}
        </div>
        {isDraft ? (
          <div className="flex flex-wrap gap-2">
            <Button
              variant="ghost"
              onClick={() => {
                discard.reset()
                setDiscarding(true)
              }}
            >
              <Trash2Icon />
              {t('planPage.plan.discard')}
            </Button>
            <Button
              variant="outline"
              onClick={onChangePeriod}
            >
              <CalendarRangeIcon />
              {t('planPage.plan.changePeriod')}
            </Button>
            <Button
              disabled={confirm.state.status === 'pending'}
              onClick={() => {
                if (removedCount > 0) {
                  confirm.reset()
                  setConfirmingOverlap(true)
                } else {
                  void confirmPlan()
                }
              }}
            >
              <CheckIcon />
              {confirm.state.status === 'pending'
                ? t('planPage.plan.confirming')
                : t('planPage.plan.confirm')}
            </Button>
          </div>
        ) : (
          <Link
            to="/shopping"
            className="inline-flex h-9 items-center gap-2 rounded-md border bg-background px-4 font-medium text-sm transition-colors hover:bg-accent [&_svg]:size-4"
          >
            <ShoppingCartIcon />
            {t('planPage.plan.shoppingLists')}
          </Link>
        )}
      </div>

      {confirm.state.status === 'failed' && !confirmingOverlap ? (
        <p
          role="alert"
          className="text-destructive text-sm"
        >
          {t('planPage.errors.confirm')}
        </p>
      ) : null}

      {children}

      <ConfirmDialog
        open={discarding}
        onOpenChange={setDiscarding}
        title={t('planPage.discardDialog.title')}
        description={t('planPage.discardDialog.description', {
          period: formatPeriod(plan.firstDay, plan.lastDay)
        })}
        confirmLabel={t('planPage.discardDialog.confirm')}
        pendingLabel={t('planPage.discardDialog.pending')}
        destructive
        pending={discard.state.status === 'pending'}
        error={
          discard.state.status === 'failed'
            ? t('planPage.errors.discard')
            : undefined
        }
        onConfirm={async () => {
          if (
            await discard.run({
              kind: 'discard',
              planId: plan.id
            })
          )
            setDiscarding(false)
        }}
      />

      <ConfirmDialog
        open={confirmingOverlap}
        onOpenChange={setConfirmingOverlap}
        title={t('planPage.overlapDialog.title')}
        description={t('planPage.overlapDialog.description')}
        confirmLabel={t('planPage.plan.confirm')}
        pendingLabel={t('planPage.plan.confirming')}
        pending={confirm.state.status === 'pending'}
        error={
          confirm.state.status === 'failed'
            ? t('planPage.errors.confirm')
            : undefined
        }
        onConfirm={async () => {
          if (await confirmPlan()) setConfirmingOverlap(false)
        }}
      >
        <div className="grid max-h-64 gap-3 overflow-y-auto text-sm">
          {[
            {
              label: t('planPage.overlapDialog.overwritten'),
              days: overlap.overwritten
            },
            {
              label: t('planPage.overlapDialog.removed'),
              days: removedLater
            },
            {
              label: t('planPage.overlapDialog.handAdded'),
              days: handAdded
            }
          ]
            .filter((group) => group.days.length > 0)
            .map((group) => (
              <div
                key={group.label}
                className="grid gap-1"
              >
                <p className="font-medium">{group.label}</p>
                <ul className="grid gap-0.5">
                  {group.days.map((removedDay) => (
                    <li
                      key={removedDay.date}
                      className="flex gap-2"
                    >
                      <span className="w-24 shrink-0 whitespace-nowrap text-muted-foreground">
                        {t('planWeeks.dayLabel', {
                          weekday: weekdayShort(removedDay.date),
                          day: formatDay(removedDay.date)
                        })}
                      </span>
                      <span>
                        {removedDay.dinner
                          ? recipeName(
                              removedDay.dinner.recipeId,
                              removedDay.dinner.recipeName
                            )
                          : removedDay.noSuitableOption
                            ? t('planWeeks.day.noSuitableRecipe')
                            : t('planWeeks.day.noDinner')}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
        </div>
      </ConfirmDialog>
    </div>
  )
}
