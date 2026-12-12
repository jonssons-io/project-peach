import { useQuery } from '@tanstack/react-query'
import { Link, useSearch } from '@tanstack/react-router'
import {
  CalendarDaysIcon,
  CalendarRangeIcon,
  CheckIcon,
  PlusIcon,
  ShoppingCartIcon,
  Trash2Icon
} from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { ConfirmDialog } from '@/components/dialog/ConfirmDialog'
import { Button } from '@/components/ui/button'
import { freezerMealsQueryOptions } from '@/features/freezer/meals-api'
import {
  ingredientsQueryOptions,
  proteinFamiliesQueryOptions
} from '@/features/ingredients/api'
import {
  type PreferredSide,
  type Recipe,
  recipesQueryOptions
} from '@/features/recipes/api'
import {
  currentPlansQueryOptions,
  type Plan,
  type StartPlanBody,
  useClearPlanDinner,
  useConfirmPlan,
  useDiscardPlan,
  useRerollPlanDay,
  useSetPlanDayExtra,
  useSetPlanDaySide,
  useSwapPlanDays
} from './api'
import {
  formatDay,
  formatPeriod,
  fromToday,
  today,
  weekdayShort
} from './dates'
import { EventDrawer, type EventTarget } from './EventDrawer'
import { eventsQueryOptions } from './events-api'
import { mergeNote } from './merge-note'
import { mergePlans, overlapOf } from './overlap'
import { PlanWeeks } from './PlanWeeks'
import { RecipeDrawer, type RecipeDrawerTarget } from './RecipeDrawer'
import { SlotPickerDrawer } from './SlotPickerDrawer'
import { StartPlanDrawer } from './StartPlanDrawer'
import { UnusedBoughtAlert } from './UnusedBoughtAlert'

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
  const plans = useQuery(currentPlansQueryOptions())
  const recipes = useQuery(recipesQueryOptions())
  const [drawer, setDrawer] = useState<DrawerState>({
    open: false
  })

  const confirmed = plans.data?.active ?? null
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

  return (
    <section className="grid gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="flex items-center gap-2 font-semibold text-2xl">
          <CalendarDaysIcon className="size-6" />
          Planering
        </h1>
        {/* A new plan can be made while one is confirmed (#85). With a
            draft, its own Ändra period button changes it instead. */}
        {confirmed && !plans.data?.draft && recipes.isSuccess ? (
          <Button
            onClick={() =>
              setDrawer({
                open: true
              })
            }
          >
            <PlusIcon />
            Ny plan
          </Button>
        ) : null}
      </div>

      {day && plans.data && !dayPlan ? (
        <p
          role="status"
          className="rounded-lg border bg-muted p-3 text-sm"
        >
          {formatDay(day)} finns inte i någon aktuell plan. Planen kan vara
          avslutad eller borttagen.
        </p>
      ) : null}

      {plans.isPending || recipes.isPending ? (
        <p className="text-muted-foreground">Laddar planen…</p>
      ) : plans.isError || recipes.isError ? (
        <div
          role="alert"
          className="grid justify-items-start gap-3"
        >
          <p>Det gick inte att hämta planen.</p>
          <Button
            variant="outline"
            onClick={() => {
              void plans.refetch()
              void recipes.refetch()
            }}
          >
            Försök igen
          </Button>
        </div>
      ) : shown.length > 0 ? (
        shown.map((plan) => (
          <PlanView
            key={plan.id}
            plan={plan}
            confirmed={confirmed}
            keepLaterDinners={plans.data.draft?.keepLaterDinners ?? true}
            recipes={recipes.data}
            onChangePeriod={() =>
              setDrawer({
                open: true,
                period: {
                  firstDay: plan.firstDay,
                  lastDay: plan.lastDay,
                  keepLaterDinners: plans.data.draft?.keepLaterDinners ?? true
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
        ))
      ) : (
        <div className="grid justify-items-start gap-3 rounded-lg border border-dashed p-6">
          <p className="font-medium">Ingen plan just nu</p>
          <p className="text-muted-foreground text-sm">
            Välj vilka dagar planen ska gälla, så föreslår appen en middag per
            dag från receptbanken. Sedan kan ni se över förslaget och bekräfta
            det.
          </p>
          {recipes.data.every((recipe) => recipe.isSide) ? (
            <p className="text-muted-foreground text-sm">
              Receptbanken har inga huvudrätter, så förslaget blir tomt. Lägg
              till recept först.
            </p>
          ) : null}
          <Button
            onClick={() =>
              setDrawer({
                open: true
              })
            }
          >
            <PlusIcon />
            Planera middagar
          </Button>
        </div>
      )}

      {/* After a change that leaves bought ingredients unused (#81). */}
      {recipes.isSuccess ? <UnusedBoughtAlert recipes={recipes.data} /> : null}

      <StartPlanDrawer
        open={drawer.open}
        period={drawer.period}
        confirmed={confirmed}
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
  const events = useQuery(eventsQueryOptions(plan.firstDay, plan.lastDay))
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

  // Plan editing (#67), on the draft and the active plan alike.
  const swap = useSwapPlanDays()
  const reroll = useRerollPlanDay()
  const setSide = useSetPlanDaySide()
  const setExtra = useSetPlanDayExtra()
  const clear = useClearPlanDinner()
  const startEdit = () => {
    setExtra.reset()
    clear.reset()
    swap.reset()
    reroll.reset()
    setSide.reset()
  }
  const onSwap = (from: string, to: string) => {
    startEdit()
    swap.mutate({
      plan,
      from,
      to
    })
  }
  const onReroll = (date: string) => {
    startEdit()
    reroll.mutate({
      plan,
      date
    })
  }

  const onSetSide = (date: string, side: PreferredSide | null) => {
    startEdit()
    setSide.mutate({
      plan,
      date,
      side
    })
  }

  return (
    <>
      {events.isError ? (
        <div
          role="alert"
          className="flex flex-wrap items-center gap-3 text-sm"
        >
          <p>Det gick inte att hämta villkoren.</p>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void events.refetch()}
          >
            Försök igen
          </Button>
        </div>
      ) : null}
      {swap.isError ? (
        <p
          role="alert"
          className="text-destructive text-sm"
        >
          Det gick inte att flytta middagen. Försök igen.
        </p>
      ) : null}
      {reroll.isError ? (
        <p
          role="alert"
          className="text-destructive text-sm"
        >
          Det gick inte att ta fram ett nytt förslag. Försök igen.
        </p>
      ) : null}
      {setExtra.isError ? (
        <p
          role="alert"
          className="text-destructive text-sm"
        >
          Det gick inte att ändra resterna. Försök igen.
        </p>
      ) : null}
      {clear.isError ? (
        <p
          role="alert"
          className="text-destructive text-sm"
        >
          Det gick inte att ta bort middagen. Försök igen.
        </p>
      ) : null}
      {setSide.isError ? (
        <p
          role="alert"
          className="text-destructive text-sm"
        >
          Det gick inte att byta tillbehör. Försök igen.
        </p>
      ) : null}
      <PlanWeeks
        plan={plan}
        onSwap={onSwap}
        onReroll={onReroll}
        onClear={(date) => {
          startEdit()
          clear.mutate({
            plan,
            date
          })
        }}
        onSetSide={onSetSide}
        onSetExtra={(date, extra) => {
          startEdit()
          setExtra.mutate({
            plan,
            date,
            extra
          })
        }}
        busy={
          swap.isPending ||
          reroll.isPending ||
          setSide.isPending ||
          setExtra.isPending ||
          clear.isPending
        }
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
                ? `Tillbehör · ${weekdayShort(date).toLowerCase()} ${formatDay(date)}`
                : `${weekdayShort(date)} ${formatDay(date)}`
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
  const confirm = useConfirmPlan()
  const discard = useDiscardPlan()
  const [discarding, setDiscarding] = useState(false)
  const [confirmingOverlap, setConfirmingOverlap] = useState(false)
  const isDraft = plan.status === 'draft'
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
  const removedCount = overlap.overwritten.length + removedLater.length
  const merged =
    isDraft && confirmed ? mergePlans(confirmed, plan, keepLaterDinners) : null
  // Texts count from today; earlier days of a running plan don't matter.
  const daysLeft = plan.days.filter((day) => day.date >= today()).length
  const recipeName = (id: string) =>
    recipes.find((recipe) => recipe.id === id)?.name ?? 'Okänt recept'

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
              {isDraft ? 'Förslag' : 'Bekräftad'}
            </span>
          </p>
          <p className="text-muted-foreground text-sm">
            {isDraft
              ? 'Se över förslaget och bekräfta det när det ser bra ut.'
              : `${daysLeft} ${daysLeft === 1 ? 'dag' : 'dagar'}${plan.firstDay < today() ? ' kvar' : ''}, en middag per dag.`}
          </p>
          {merged ? (
            <p className="text-amber-900 text-sm dark:text-amber-200">
              {mergeNote(merged, overlap.overwritten, removedLater, today())}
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
              Släng förslaget
            </Button>
            <Button
              variant="outline"
              onClick={onChangePeriod}
            >
              <CalendarRangeIcon />
              Ändra period
            </Button>
            <Button
              disabled={confirm.isPending}
              onClick={() => {
                if (removedCount > 0) {
                  confirm.reset()
                  setConfirmingOverlap(true)
                } else {
                  confirm.mutate(plan)
                }
              }}
            >
              <CheckIcon />
              {confirm.isPending ? 'Bekräftar…' : 'Bekräfta plan'}
            </Button>
          </div>
        ) : (
          <Link
            to="/shopping"
            className="inline-flex h-9 items-center gap-2 rounded-md border bg-background px-4 font-medium text-sm transition-colors hover:bg-accent [&_svg]:size-4"
          >
            <ShoppingCartIcon />
            Inköpslistor
          </Link>
        )}
      </div>

      {confirm.isError && !confirmingOverlap ? (
        <p
          role="alert"
          className="text-destructive text-sm"
        >
          Det gick inte att bekräfta planen. Försök igen.
        </p>
      ) : null}

      {children}

      <ConfirmDialog
        open={discarding}
        onOpenChange={setDiscarding}
        title="Släng förslaget?"
        description={`Förslaget för ${formatPeriod(plan.firstDay, plan.lastDay)} tas bort. Ni kan starta en ny plan efteråt.`}
        confirmLabel="Släng"
        pendingLabel="Slänger…"
        destructive
        pending={discard.isPending}
        error={
          discard.isError
            ? 'Det gick inte att slänga förslaget. Försök igen.'
            : undefined
        }
        onConfirm={() =>
          discard.mutate(plan, {
            onSuccess: () => setDiscarding(false)
          })
        }
      />

      <ConfirmDialog
        open={confirmingOverlap}
        onOpenChange={setConfirmingOverlap}
        title="Skriva över planerade middagar?"
        description="De här dagarna i den bekräftade planen ändras. Frysvaror som var avsatta för dem går tillbaka till frysen, och deras kalenderhändelser tas bort."
        confirmLabel="Bekräfta plan"
        pendingLabel="Bekräftar…"
        pending={confirm.isPending}
        error={
          confirm.isError
            ? 'Det gick inte att bekräfta planen. Försök igen.'
            : undefined
        }
        onConfirm={() =>
          confirm.mutate(plan, {
            onSuccess: () => setConfirmingOverlap(false)
          })
        }
      >
        <div className="grid max-h-64 gap-3 overflow-y-auto text-sm">
          {[
            {
              label: 'Skrivs över av den nya planen',
              days: overlap.overwritten
            },
            {
              label: 'Tas bort',
              days: removedLater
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
                        {weekdayShort(removedDay.date)}{' '}
                        {formatDay(removedDay.date)}
                      </span>
                      <span>
                        {removedDay.dinner
                          ? recipeName(removedDay.dinner.recipeId)
                          : removedDay.noSuitableOption
                            ? 'Inget passande recept'
                            : 'Ingen middag'}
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
