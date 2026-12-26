import { useQuery } from '@tanstack/react-query'
import {
  CircleCheckIcon,
  HeartIcon,
  SearchIcon,
  SnowflakeIcon,
  TriangleAlertIcon
} from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { DrawerShell } from '@/components/drawer/DrawerShell'
import { Field } from '@/components/form/Field'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  type FreezerMeal,
  freezerMealsQueryOptions
} from '@/features/freezer/meals-api'
import type { Ingredient, ProteinFamily } from '@/features/ingredients/api'
import { FROZEN_TEXT, FrozenIcon } from '@/features/ingredients/icons'
import type { Recipe } from '@/features/recipes/api'
import { cookingTime } from '@/features/recipes/labels'
import { recipeEmoji, recipeProtein } from '@/features/recipes/protein'
import { longestMinutes } from '@/features/recipes/sides'
import { cn } from '@/lib/utils'
import type { Plan, PlanDay } from './api'
import { eventsPeriodOf, formatDay, weekdayShort } from './dates'
import { decidingEvent } from './day-kind'
import { candidatesQueryOptions, type SlotCandidate } from './days-api'
import { type PlanEdit, type PlanEditState, usePlanEdit } from './edits'
import { eventKindLabel, kindBlockedOn } from './events'
import { eventsQueryOptions } from './events-api'
import { coverageLabel, plannedPackLines } from './freezer-packs'
import { hasNoCooking } from './no-cooking'
import { candidateRuleLabel, noSuitableOptionLines } from './slot-rules'

type SlotPickerDrawerProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  /**
   * The plan the day belongs to. Without one the picker works on a single
   * day with the day-level endpoints, as the calendar does (#136): it needs
   * `days`, and eating ready-made boxes isn't offered.
   */
  plan?: Plan
  /** Without a plan: the planned days around the day. */
  days?: PlanDay[]
  /** Replaces the drawer's title. */
  title?: string
  /** Shown above the list, e.g. the day's current dinner. */
  current?: ReactNode
  /** YYYY-MM-DD; kept while the drawer animates closed. */
  date?: string
  recipes: Recipe[]
  ingredients?: Ingredient[]
  proteinFamilies?: ProteinFamily[]
}

/** The protein filter's value for recipes without a main protein. */
const NO_PROTEIN = 'none'
/**
 * The protein filter's value for recipes whose main protein has a pack no
 * other day has claimed (#69).
 */
const IN_FREEZER = 'unclaimed'

/** A favourite's filled heart, as on the recipes page (#327). */
const FAVOURITE_HEART = 'fill-current text-rose-600 dark:text-rose-400'

const collator = new Intl.Collator('sv')

/**
 * The ready-made boxes of each recipe that the day can eat: in the freezer
 * and not reserved, or frozen by an earlier day's dinner (#71).
 */
function freeBoxes(meals: FreezerMeal[], date: string) {
  const byRecipe = new Map<string, FreezerMeal[]>()
  for (const meal of meals) {
    if (meal.plannedFor !== null) continue
    if (meal.plannedFrom !== null && meal.plannedFrom >= date) continue
    byRecipe.set(meal.recipeId, [
      ...(byRecipe.get(meal.recipeId) ?? []),
      meal
    ])
  }
  return byRecipe
}

/**
 * The boxes to take for a day of `servings`: the ones in the freezer
 * first, oldest first, then the planned ones, until they're enough; all of
 * them when they aren't.
 */
export function boxesToTake(
  boxes: FreezerMeal[],
  servings: number
): FreezerMeal[] {
  const sorted = [
    ...boxes
  ].sort(
    (a, b) =>
      Number(a.plannedFrom !== null) - Number(b.plannedFrom !== null) ||
      a.addedOn.localeCompare(b.addedOn)
  )
  const taken: FreezerMeal[] = []
  let sum = 0
  for (const box of sorted) {
    if (sum >= servings) break
    taken.push(box)
    sum += box.servings
  }
  return taken
}

/**
 * How many servings the day eats: its dinner's own, without servings it
 * cooks for later (#71), or else the plan's most common.
 */
function dayServings(days: PlanDay[], date: string): number {
  const own = (day: PlanDay) =>
    day.dinner ? day.dinner.servings - (day.dinner.extra?.servings ?? 0) : 0
  const day = days.find((d) => d.date === date)
  if (day?.dinner) return own(day)
  const counts = new Map<number, number>()
  for (const other of days) {
    const servings = own(other)
    if (servings > 0) counts.set(servings, (counts.get(servings) ?? 0) + 1)
  }
  return (
    [
      ...counts
    ].sort((a, b) => b[1] - a[1])[0]?.[0] ?? 4
  )
}

/** The recipe being placed, or the first box being taken. */
function placingId(state: PlanEditState): string | undefined {
  if (state.status !== 'pending') return undefined
  if (state.edit.kind === 'place') return state.edit.recipeId
  if (state.edit.kind === 'takeFromFreezer') return state.edit.mealIds[0]
  return undefined
}

/**
 * The empty-slot picker (#65): every main recipe for a day, fewest broken
 * rules first, with the rules each would break. Picking one places it on
 * the day: an empty day, or a day whose dinner it replaces (#67).
 */
export function SlotPickerDrawer({
  open,
  onOpenChange,
  plan,
  days = [],
  title,
  current,
  date,
  recipes,
  ingredients = [],
  proteinFamilies = []
}: SlotPickerDrawerProps) {
  const { t } = useTranslation()
  // Picking a recipe, or eating ready-made boxes through a Rester
  // condition (#61). Without a plan, edits.ts sends a pick to the day itself.
  const edit = usePlanEdit()
  const setOpen = (next: boolean) => {
    if (!next) edit.reset()
    onOpenChange(next)
  }
  const run = async (next: PlanEdit) => {
    if (await edit.run(next)) setOpen(false)
  }
  const { state } = edit

  return (
    <DrawerShell
      open={open}
      onOpenChange={setOpen}
      title={title ?? t('planForms.slotPicker.title')}
      description={
        date
          ? t('planForms.slotPicker.description', {
              day: `${weekdayShort(date)} ${formatDay(date)}`
            })
          : undefined
      }
    >
      {open && date ? (
        <CandidateList
          key={`${plan?.id ?? 'days'}-${date}`}
          plan={plan}
          days={plan?.days ?? days}
          current={current}
          date={date}
          recipes={recipes}
          ingredients={ingredients}
          proteinFamilies={proteinFamilies}
          placingId={placingId(state)}
          error={
            state.status !== 'failed'
              ? undefined
              : state.edit.kind === 'takeFromFreezer'
                ? t('planForms.slotPicker.takeFailed')
                : state.problem === 'needsCooking'
                  ? t('planForms.slotPicker.placeNeedsCooking')
                  : t('planForms.slotPicker.placeFailed')
          }
          onTake={(mealIds) =>
            run({
              kind: 'takeFromFreezer',
              date,
              mealIds
            })
          }
          onPick={(recipeId) =>
            run({
              kind: 'place',
              planId: plan?.id,
              date,
              recipeId
            })
          }
        />
      ) : null}
    </DrawerShell>
  )
}

function CandidateList({
  plan,
  days,
  current,
  date,
  recipes,
  ingredients,
  proteinFamilies,
  placingId,
  error,
  onPick,
  onTake
}: {
  plan?: Plan
  days: PlanDay[]
  current?: ReactNode
  date: string
  recipes: Recipe[]
  ingredients: Ingredient[]
  proteinFamilies: ProteinFamily[]
  /** The recipe being placed, or the first box being taken. */
  placingId?: string
  error?: string
  onPick: (recipeId: string) => void
  /** Eats these ready-made boxes on the day instead of cooking. */
  onTake: (mealIds: string[]) => void
}) {
  const { t } = useTranslation()
  const candidates = useQuery(candidatesQueryOptions(plan?.id, date))
  const meals = useQuery(freezerMealsQueryOptions())
  const period = plan
    ? eventsPeriodOf(plan)
    : {
        from: date,
        to: date
      }
  const events = useQuery(eventsQueryOptions(period.from, period.to))
  const [search, setSearch] = useState('')
  const [protein, setProtein] = useState('')
  const [readyMade, setReadyMade] = useState(false)
  const [favouritesOnly, setFavouritesOnly] = useState(false)

  // A day outside a plan can't eat ready-made boxes: that needs a condition
  // on a day of the plan.
  const boxes = freeBoxes(
    plan ? (meals.data ?? []).flatMap((group) => group.meals) : [],
    date
  )
  const servings = dayServings(days, date)
  // Why the day can't eat boxes, e.g. a condition that doesn't go with it.
  const takeBlocked = events.data
    ? kindBlockedOn('needLeftovers', date, events.data)
    : t('planForms.slotPicker.loadingEvents')

  const rows = (candidates.data ?? []).flatMap((candidate) => {
    const recipe = recipes.find((r) => r.id === candidate.recipeId)
    return recipe
      ? [
          {
            candidate,
            recipe,
            protein: recipeProtein(recipe, ingredients, proteinFamilies)
          }
        ]
      : []
  })

  // The proteins in use, A–Ö, then recipes without one.
  const proteinOptions = [
    ...new Map(
      rows.flatMap((row) =>
        row.protein
          ? [
              [
                row.protein.ingredient.id,
                row.protein.ingredient.name
              ] as const
            ]
          : []
      )
    )
  ]
    .sort(([, a], [, b]) => collator.compare(a, b))
    .map(([value, label]) => ({
      value,
      label
    }))
  if (rows.some((row) => !row.protein)) {
    proteinOptions.push({
      value: NO_PROTEIN,
      label: t('planForms.slotPicker.noProtein')
    })
  }

  // Why the planner left the day empty, as on the day before (#63).
  const flag = days.find((d) => d.date === date)?.noSuitableOption
  const reasons = flag
    ? noSuitableOptionLines(flag, date, {
        ingredients,
        proteinFamilies,
        recipes
      })
    : []

  // A day outside a plan with a no-dinner or leftovers condition takes no
  // dinner (422); it doesn't even show as planned, so say why (#136).
  const blockingEvent = plan
    ? undefined
    : decidingEvent(events.data?.filter((e) => e.date === date) ?? [])
  const blockedReason = blockingEvent
    ? t('planForms.slotPicker.dayBlocked', {
        kind: eventKindLabel(blockingEvent.kind)
      })
    : undefined
  // The candidates are then only what the day can have (#342).
  const noCooking = hasNoCooking(
    events.data?.filter((e) => e.date === date) ?? []
  )
  // Wait for the conditions before a recipe can be picked.
  const locked = !plan && (events.isPending || !!blockingEvent)

  const query = search.trim().toLocaleLowerCase('sv')
  const favourites = rows.filter((row) => row.recipe.favourite).length
  const withBoxes = rows.filter((row) => boxes.has(row.recipe.id)).length
  const shown = rows.filter(
    (row) =>
      (!readyMade || boxes.has(row.recipe.id)) &&
      (!favouritesOnly || row.recipe.favourite) &&
      (query === '' ||
        row.recipe.name.toLocaleLowerCase('sv').includes(query)) &&
      (protein === '' ||
        (protein === NO_PROTEIN
          ? !row.protein
          : protein === IN_FREEZER
            ? row.candidate.packs.some(
                (pack) => pack.ingredientId === row.protein?.ingredient.id
              )
            : row.protein?.ingredient.id === protein))
  )

  const readyFor = (recipeBoxes?: FreezerMeal[]): ReadyMade | undefined => {
    if (!recipeBoxes) return undefined
    const taken = boxesToTake(recipeBoxes, servings)
    return {
      total: recipeBoxes.reduce((sum, box) => sum + box.servings, 0),
      taking: taken.reduce((sum, box) => sum + box.servings, 0),
      blocked: takeBlocked,
      onTake: () => onTake(taken.map((box) => box.id))
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {current}
      {reasons.length > 0 ? (
        <section
          aria-labelledby="slot-picker-reasons"
          className="mx-4 mt-4 grid shrink-0 gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-amber-900 text-sm dark:text-amber-200"
        >
          <h3
            id="slot-picker-reasons"
            className="font-medium"
          >
            {t('planForms.slotPicker.reasonsTitle')}
          </h3>
          <ul className="grid list-disc gap-1 pl-5">
            {reasons.map((line) => (
              <li
                key={line}
                className="break-words"
              >
                {line}
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      <div className="grid shrink-0 gap-3 border-b p-4 sm:grid-cols-2">
        <Field label={t('planForms.slotPicker.searchLabel')}>
          {(control) => (
            <div className="relative">
              <SearchIcon
                aria-hidden="true"
                className="-translate-y-1/2 pointer-events-none absolute top-1/2 left-2.5 size-4 text-muted-foreground"
              />
              <Input
                {...control}
                type="search"
                placeholder={t('planForms.slotPicker.searchPlaceholder')}
                className="pl-8"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
            </div>
          )}
        </Field>
        <Field label={t('planForms.slotPicker.proteinLabel')}>
          {(control) => (
            <select
              {...control}
              className="h-9 w-full min-w-0 cursor-pointer rounded-md border border-input bg-transparent px-3 text-base shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 md:text-sm dark:bg-input/30"
              value={protein}
              onChange={(event) => setProtein(event.target.value)}
            >
              <option value="">{t('planForms.slotPicker.allProteins')}</option>
              <option value={IN_FREEZER}>
                {t('planForms.slotPicker.inFreezer')}
              </option>
              {proteinOptions.map((option) => (
                <option
                  key={option.value}
                  value={option.value}
                >
                  {option.label}
                </option>
              ))}
            </select>
          )}
        </Field>
      </div>

      {favourites > 0 || favouritesOnly || withBoxes > 0 || readyMade ? (
        <div className="flex shrink-0 flex-wrap gap-2 border-b px-4 py-3">
          {favourites > 0 || favouritesOnly ? (
            <Button
              variant="outline"
              size="sm"
              aria-pressed={favouritesOnly}
              className={cn(
                favouritesOnly &&
                  'border-rose-500/60 bg-rose-500/15 hover:bg-rose-500/20'
              )}
              onClick={() => setFavouritesOnly((on) => !on)}
            >
              <HeartIcon className={FAVOURITE_HEART} />
              {t('planForms.slotPicker.favouritesFilter', {
                recipes: favourites
              })}
            </Button>
          ) : null}
          {withBoxes > 0 || readyMade ? (
            <Button
              variant="outline"
              size="sm"
              aria-pressed={readyMade}
              className={cn(
                readyMade &&
                  'border-sky-500/60 bg-sky-500/15 hover:bg-sky-500/20'
              )}
              onClick={() => setReadyMade((on) => !on)}
            >
              <SnowflakeIcon className={FROZEN_TEXT} />
              {t('planForms.slotPicker.readyMadeFilter', {
                recipes: withBoxes
              })}
            </Button>
          ) : null}
        </div>
      ) : null}

      {blockedReason ? (
        <p
          role="status"
          className="shrink-0 px-4 pt-3 text-amber-900 text-sm dark:text-amber-200"
        >
          {blockedReason}
        </p>
      ) : null}

      {error ? (
        <p
          role="alert"
          className="shrink-0 px-4 pt-3 text-destructive text-sm"
        >
          {error}
        </p>
      ) : null}

      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {candidates.isPending ? (
          <p className="text-muted-foreground text-sm">
            {t('planForms.slotPicker.loadingRecipes')}
          </p>
        ) : candidates.isError ? (
          <div
            role="alert"
            className="grid justify-items-start gap-3 text-sm"
          >
            <p>{t('planForms.slotPicker.loadFailed')}</p>
            <Button
              variant="outline"
              size="sm"
              onClick={() => void candidates.refetch()}
            >
              {t('common.retry')}
            </Button>
          </div>
        ) : rows.length === 0 ? (
          <p className="text-muted-foreground text-sm">
            {noCooking
              ? t('planForms.slotPicker.noneWithoutCooking')
              : t('planForms.slotPicker.noMains')}
          </p>
        ) : shown.length === 0 ? (
          <p className="text-muted-foreground text-sm">
            {t('planForms.slotPicker.noMatches')}
          </p>
        ) : (
          <ul
            aria-label={t('planForms.slotPicker.listLabel')}
            className="grid gap-2"
          >
            {shown.map((row) => (
              <li key={row.recipe.id}>
                <CandidateRow
                  date={date}
                  candidate={row.candidate}
                  recipe={row.recipe}
                  emoji={recipeEmoji(row.recipe.emoji, row.protein)}
                  proteinName={row.protein?.ingredient.name}
                  names={{
                    ingredients,
                    proteinFamilies,
                    recipes
                  }}
                  packLines={plannedPackLines(row.candidate.packs, ingredients)}
                  ready={readyFor(boxes.get(row.recipe.id))}
                  placing={
                    placingId === row.recipe.id ||
                    boxes
                      .get(row.recipe.id)
                      ?.some((box) => box.id === placingId) === true
                  }
                  disabled={placingId !== undefined || locked}
                  onPick={() => onPick(row.recipe.id)}
                />
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}

/** A recipe's ready-made boxes, and taking them instead of cooking. */
type ReadyMade = {
  /** All its boxes' servings. */
  total: number
  /** The servings of the boxes the day would take. */
  taking: number
  /** Why the day can't take them, if it can't. */
  blocked?: string
  onTake: () => void
}

function CandidateRow({
  date,
  candidate,
  recipe,
  emoji,
  proteinName,
  names,
  packLines,
  ready,
  placing,
  disabled,
  onPick
}: {
  date: string
  candidate: SlotCandidate
  recipe: Recipe
  emoji: string
  proteinName?: string
  names: Parameters<typeof candidateRuleLabel>[2]
  /** The unclaimed freezer packs the recipe would use (#69). */
  packLines: string[]
  /** Set when the freezer has ready-made boxes of the recipe. */
  ready?: ReadyMade
  placing: boolean
  disabled: boolean
  onPick: () => void
}) {
  const { t } = useTranslation()
  const lines = candidate.brokenRules.map((rule) =>
    candidateRuleLabel(rule, date, names)
  )
  // The main and its sides are cooked at the same time, so the longest time
  // counts (#362). A varied side isn't picked yet: only the one a rule names
  // is known to come along.
  const minutes = Math.max(
    longestMinutes(
      recipe,
      recipe.sides.filter((side) => side.always),
      names?.recipes ?? []
    ),
    ...candidate.brokenRules.map((rule) =>
      'side' in rule && rule.side ? rule.side.cookingMinutes : 0
    )
  )
  const card = cn(
    'grid w-full gap-1.5 rounded-lg border bg-card p-3 text-left',
    placing && 'border-primary'
  )
  const content = (
    <>
      <span className="flex items-baseline justify-between gap-3">
        <span className="min-w-0 break-words font-medium text-sm">
          <span aria-hidden="true">{emoji} </span>
          {recipe.name}
          {recipe.favourite ? (
            <>
              <HeartIcon
                aria-hidden="true"
                className={cn('ml-1.5 inline size-3.5', FAVOURITE_HEART)}
              />
              <span className="sr-only">
                {` ${t('planForms.slotPicker.favourite')}`}
              </span>
            </>
          ) : null}
        </span>
        <span className="shrink-0 text-muted-foreground text-xs">
          {placing ? t('planForms.slotPicker.placing') : cookingTime(minutes)}
        </span>
      </span>
      {proteinName ? (
        <span className="text-muted-foreground text-xs">{proteinName}</span>
      ) : null}
      <span className="flex flex-wrap items-center gap-1">
        {candidate.coverage !== 'none' ? (
          <span
            className={cn(
              'inline-flex items-center gap-1 rounded-full bg-sky-500/15 px-2 py-0.5 text-xs [&_svg]:size-3 [&_svg]:shrink-0',
              FROZEN_TEXT
            )}
          >
            <FrozenIcon />
            {coverageLabel(candidate.coverage)}
          </span>
        ) : null}
        {lines.length > 0 ? (
          <>
            <span className="sr-only">{t('planForms.slotPicker.breaks')}</span>
            {lines.map((line) => (
              <span
                key={line}
                className="inline-flex max-w-full items-start gap-1 rounded-full bg-amber-500/15 px-2 py-0.5 text-amber-900 text-xs dark:text-amber-200 [&_svg]:mt-px [&_svg]:size-3 [&_svg]:shrink-0"
              >
                <TriangleAlertIcon aria-hidden="true" />
                <span className="break-words">{line}</span>
              </span>
            ))}
          </>
        ) : (
          <span className="inline-flex items-center gap-1 text-emerald-700 text-xs dark:text-emerald-400 [&_svg]:size-3">
            <CircleCheckIcon aria-hidden="true" />
            {t('planForms.slotPicker.breaksNone')}
          </span>
        )}
      </span>
      {packLines.length > 0 ? (
        <span className="break-words text-muted-foreground text-xs">
          <span className="sr-only">{`${t('planForms.slotPicker.fromFreezer')} `}</span>
          {packLines.join(' · ')}
        </span>
      ) : null}
    </>
  )
  // Without ready-made boxes, the whole card cooks the recipe.
  if (!ready) {
    return (
      <button
        type="button"
        disabled={disabled}
        onClick={onPick}
        className={cn(
          card,
          'cursor-pointer outline-none transition-colors hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:cursor-default disabled:opacity-60',
          placing && 'disabled:opacity-100'
        )}
      >
        {content}
      </button>
    )
  }
  // With them, cooking it again and eating the boxes are two choices.
  return (
    <div className={cn(card, disabled && !placing && 'opacity-60')}>
      {content}
      <span
        className={cn(
          'inline-flex items-center gap-1 text-xs [&_svg]:size-3 [&_svg]:shrink-0',
          FROZEN_TEXT
        )}
      >
        <SnowflakeIcon aria-hidden="true" />
        {t('planForms.slotPicker.readyTotal', {
          servings: ready.total
        })}
      </span>
      <span className="mt-1 flex flex-wrap gap-2">
        <Button
          variant="outline"
          size="sm"
          disabled={disabled}
          aria-label={t('planForms.slotPicker.cookLabel', {
            name: recipe.name
          })}
          onClick={onPick}
        >
          {t('planForms.slotPicker.cook')}
        </Button>
        <Button
          variant="outline"
          size="sm"
          disabled={disabled || !!ready.blocked}
          aria-label={t('planForms.slotPicker.takeLabel', {
            servings: ready.taking,
            name: recipe.name
          })}
          className="border-sky-500/60 text-sky-700 hover:bg-sky-500/10 dark:text-sky-300"
          onClick={ready.onTake}
        >
          <SnowflakeIcon />
          {t('planForms.slotPicker.take', {
            servings: ready.taking
          })}
        </Button>
      </span>
      {ready.blocked ? (
        <span className="text-muted-foreground text-xs">{ready.blocked}</span>
      ) : null}
    </div>
  )
}
