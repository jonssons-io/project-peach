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
import {
  ingredientsQueryOptions,
  proteinFamiliesQueryOptions
} from '@/features/ingredients/api'
import { type Recipe, recipesQueryOptions } from '@/features/recipes/api'
import {
  currentPlansQueryOptions,
  type Plan,
  type PlanPeriod,
  useConfirmPlan,
  useDiscardPlan,
  useRerollPlanDay,
  useSwapPlanDays
} from './api'
import { formatDay, formatPeriod, today, weekdayShort } from './dates'
import { EventDrawer, type EventTarget } from './EventDrawer'
import { eventsQueryOptions } from './events-api'
import { PlanWeeks } from './PlanWeeks'
import { RecipeDrawer, type RecipeDrawerTarget } from './RecipeDrawer'
import { SlotPickerDrawer } from './SlotPickerDrawer'
import { StartPlanDrawer } from './StartPlanDrawer'

/** The period stays set while the drawer animates closed. */
type DrawerState = {
  open: boolean
  period?: PlanPeriod
}

/**
 * The planner: the draft being worked on, or else the active plan, or a
 * prompt to start one.
 */
export function PlanPage() {
  const plans = useQuery(currentPlansQueryOptions())
  const recipes = useQuery(recipesQueryOptions())
  const [drawer, setDrawer] = useState<DrawerState>({
    open: false
  })

  // A calendar entry links to its day (#83): show the plan covering it.
  const { day } = useSearch({
    from: '/_authenticated/'
  })
  const dayPlan = day
    ? [
        plans.data?.active,
        plans.data?.draft
      ].find((p) => p && p.firstDay <= day && day <= p.lastDay)
    : undefined
  const plan =
    dayPlan ?? (plans.data ? (plans.data.draft ?? plans.data.active) : null)

  return (
    <section className="grid gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="flex items-center gap-2 font-semibold text-2xl">
          <CalendarDaysIcon className="size-6" />
          Planering
        </h1>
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
      ) : plan ? (
        <PlanView
          plan={plan}
          onChangePeriod={() =>
            setDrawer({
              open: true,
              period: {
                firstDay: plan.firstDay,
                lastDay: plan.lastDay
              }
            })
          }
        >
          <PlanDays
            plan={plan}
            recipes={recipes.data}
            highlightDay={dayPlan ? day : undefined}
          />
        </PlanView>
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

      <StartPlanDrawer
        open={drawer.open}
        period={drawer.period}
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
  const startEdit = () => {
    swap.reset()
    reroll.reset()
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
      <PlanWeeks
        plan={plan}
        onSwap={onSwap}
        onReroll={onReroll}
        busy={swap.isPending || reroll.isPending}
        ingredients={ingredients.data}
        proteinFamilies={proteinFamilies.data}
        recipes={recipes}
        today={today()}
        highlightDay={highlightDay}
        events={events.data}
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
              description: `${weekdayShort(date)} ${formatDay(date)}`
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
  onChangePeriod,
  children
}: {
  plan: Plan
  onChangePeriod: () => void
  children: ReactNode
}) {
  const confirm = useConfirmPlan()
  const discard = useDiscardPlan()
  const [discarding, setDiscarding] = useState(false)
  const isDraft = plan.status === 'draft'

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="grid gap-1">
          <p className="flex flex-wrap items-center gap-2 font-medium text-lg">
            {formatPeriod(plan.firstDay, plan.lastDay)}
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
              : `${plan.days.length} dagar, en middag per dag.`}
          </p>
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
              onClick={() => confirm.mutate(plan)}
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

      {confirm.isError ? (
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
    </div>
  )
}
