import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import {
  BoxIcon,
  CalendarCheckIcon,
  ChevronDownIcon,
  PencilIcon,
  PlusIcon,
  SnowflakeIcon,
  Trash2Icon
} from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { offlineRemoveMessage } from '@/api/offline'
import { problemCode } from '@/api/problem'
import { ConfirmDialog } from '@/components/dialog/ConfirmDialog'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger
} from '@/components/ui/dropdown-menu'
import {
  ingredientsQueryOptions,
  type UnusedIngredient
} from '@/features/ingredients/api'
import { FrozenIcon } from '@/features/ingredients/icons'
import { unusedIngredientText } from '@/features/ingredients/labels'
import { formatDay, today, weekdayShort } from '@/features/plan/dates'
import { recipesQueryOptions } from '@/features/recipes/api'
import { UnusedNote } from '@/features/recipes/UnusedNote'
import { cn } from '@/lib/utils'
import {
  type FreezerPack,
  freezerPacksQueryOptions,
  useDeleteFreezerPack
} from './api'
import { ReadyMealIcon } from './icons'
import {
  chipLabel,
  formatServings,
  formatSize,
  groupMeals,
  groupStash,
  isLoose,
  type MealGroup,
  type StashGroup,
  sizeChips
} from './labels'
import { MealDrawer } from './MealDrawer'
import {
  type FreezerMeal,
  freezerMealsQueryOptions,
  useDeleteFreezerMeal
} from './meals-api'
import { PackDrawer } from './PackDrawer'

/** The pack and ingredient stay set while the drawer animates closed. */
type DrawerState = {
  open: boolean
  pack?: FreezerPack
  ingredientId?: string
}

/** The meal and recipe stay set while the drawer animates closed. */
type MealDrawerState = {
  open: boolean
  meal?: FreezerMeal
  recipeId?: string
}

type Deleting =
  | {
      kind: 'pack'
      pack: FreezerPack
      /** The confirm dialog's title. */
      title: string
    }
  | {
      kind: 'meal'
      meal: FreezerMeal
      /** The confirm dialog's title. */
      title: string
    }

/**
 * The Freezer Stash: ready-made meals grouped per recipe first, then every
 * pack grouped per ingredient.
 */
export function FreezerPage({
  highlightIngredientId
}: {
  /** Marked and scrolled to, when it is in the freezer (#393). */
  highlightIngredientId?: string
}) {
  const { t } = useTranslation()
  const stash = useQuery(freezerPacksQueryOptions())
  const ingredients = useQuery(ingredientsQueryOptions())
  const meals = useQuery(freezerMealsQueryOptions())
  const recipes = useQuery(recipesQueryOptions())
  const [drawer, setDrawer] = useState<DrawerState>({
    open: false
  })
  const [mealDrawer, setMealDrawer] = useState<MealDrawerState>({
    open: false
  })
  const [deleting, setDeleting] = useState<Deleting>()
  const removePack = useDeleteFreezerPack()
  const removeMeal = useDeleteFreezerMeal()
  const remove = deleting?.kind === 'meal' ? removeMeal : removePack
  const queries = [
    stash,
    ingredients,
    meals,
    recipes
  ]

  const openNew = (ingredientId?: string) =>
    setDrawer({
      open: true,
      ingredientId
    })
  const openEdit = (pack: FreezerPack) =>
    setDrawer({
      open: true,
      pack
    })
  const askDelete = (pack: FreezerPack, title: string) => {
    removePack.reset()
    setDeleting({
      kind: 'pack',
      pack,
      title
    })
  }
  const openNewMeal = (recipeId?: string) =>
    setMealDrawer({
      open: true,
      recipeId
    })
  const openEditMeal = (meal: FreezerMeal) =>
    setMealDrawer({
      open: true,
      meal
    })
  const askDeleteMeal = (meal: FreezerMeal, title: string) => {
    removeMeal.reset()
    setDeleting({
      kind: 'meal',
      meal,
      title
    })
  }

  const groups =
    stash.data && ingredients.data
      ? groupStash(stash.data, ingredients.data)
      : []
  const mealGroups =
    meals.data && recipes.data ? groupMeals(meals.data, recipes.data) : []

  return (
    <section className="grid gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="flex items-center gap-2 font-semibold text-2xl">
          <FrozenIcon className="size-6" />
          {t('freezer.page.title')}
        </h1>
        <AddMenu
          onMeal={() => openNewMeal()}
          onPack={() => openNew()}
        />
      </div>

      {queries.some((q) => q.isPending) ? (
        <p className="text-muted-foreground">{t('freezer.page.loading')}</p>
      ) : queries.some((q) => q.isError) ? (
        <div
          role="alert"
          className="grid justify-items-start gap-3"
        >
          <p>{t('freezer.page.loadFailed')}</p>
          <Button
            variant="outline"
            onClick={() => {
              for (const query of queries) {
                if (query.isError) void query.refetch()
              }
            }}
          >
            {t('common.retry')}
          </Button>
        </div>
      ) : groups.length === 0 && mealGroups.length === 0 ? (
        <div className="grid justify-items-start gap-3 rounded-lg border border-dashed p-6">
          <p className="font-medium">{t('freezer.page.emptyTitle')}</p>
          <p className="text-muted-foreground text-sm">
            {t('freezer.page.emptyDescription')}
          </p>
          <div className="flex flex-wrap gap-2">
            <Button
              variant="outline"
              onClick={() => openNewMeal()}
            >
              <ReadyMealIcon />
              {t('freezer.page.readyMeal')}
            </Button>
            <Button
              variant="outline"
              onClick={() => openNew()}
            >
              <FrozenIcon />
              {t('freezer.page.ingredient')}
            </Button>
          </div>
        </div>
      ) : (
        <div className="grid gap-6">
          <MealSection
            groups={mealGroups}
            onAdd={openNewMeal}
            onEdit={openEditMeal}
            onDelete={askDeleteMeal}
          />
          <StashSection
            title={t('freezer.page.wholePacksTitle')}
            groups={groups.filter((g) => !isLoose(g))}
            highlightIngredientId={highlightIngredientId}
            onAdd={openNew}
            onEdit={openEdit}
            onDelete={askDelete}
          />
          <StashSection
            title={t('freezer.page.looseTitle')}
            loose
            groups={groups.filter(isLoose)}
            highlightIngredientId={highlightIngredientId}
            onAdd={openNew}
            onEdit={openEdit}
            onDelete={askDelete}
          />
        </div>
      )}

      <PackDrawer
        open={drawer.open}
        pack={drawer.pack}
        ingredientId={drawer.ingredientId}
        onOpenChange={(open) =>
          setDrawer((current) => ({
            ...current,
            open
          }))
        }
      />

      <MealDrawer
        open={mealDrawer.open}
        meal={mealDrawer.meal}
        recipeId={mealDrawer.recipeId}
        onOpenChange={(open) =>
          setMealDrawer((current) => ({
            ...current,
            open
          }))
        }
      />

      <ConfirmDialog
        open={deleting !== undefined}
        onOpenChange={(open) => {
          if (!open) setDeleting(undefined)
        }}
        title={deleting?.title ?? t('freezer.confirmRemove.titleFallback')}
        description={
          deleting?.kind === 'meal'
            ? t('freezer.confirmRemove.descriptionMeal')
            : deleting?.kind === 'pack' && deleting.pack.heldAmount > 0
              ? t('freezer.confirmRemove.descriptionPackHeld', {
                  size: formatSize(
                    deleting.pack.heldAmount,
                    groups.find(
                      (group) =>
                        group.ingredientId === deleting.pack.ingredientId
                    )?.ingredient
                  )
                })
              : t('freezer.confirmRemove.descriptionPack')
        }
        confirmLabel={t('common.remove')}
        pendingLabel={t('freezer.confirmRemove.removing')}
        destructive
        pending={remove.isPending}
        error={
          remove.isError
            ? (offlineRemoveMessage(remove.error) ??
              (deleting?.kind === 'meal'
                ? problemCode(remove.error) === 'plannedMeal'
                  ? t('freezer.confirmRemove.failedPlanned')
                  : t('freezer.confirmRemove.failedMeal')
                : t('freezer.confirmRemove.failedPack')))
            : undefined
        }
        onConfirm={() => {
          if (!deleting) return
          const done = {
            onSuccess: () => setDeleting(undefined)
          }
          if (deleting.kind === 'meal') removeMeal.mutate(deleting.meal, done)
          else removePack.mutate(deleting.pack, done)
        }}
      />
    </section>
  )
}

type RowActions = {
  onAdd: (ingredientId: string) => void
  onEdit: (pack: FreezerPack) => void
  /** `title` is the confirm dialog's title. */
  onDelete: (pack: FreezerPack, title: string) => void
}

/** Whole packs or loose items: one row per ingredient. Hidden when empty. */
function StashSection({
  title,
  loose = false,
  groups,
  highlightIngredientId,
  ...actions
}: RowActions & {
  title: string
  /** Loose rows also show the total, since bags are used a bit at a time. */
  loose?: boolean
  groups: StashGroup[]
  highlightIngredientId?: string
}) {
  if (groups.length === 0) return null
  return (
    <section
      aria-label={title}
      className="grid gap-2"
    >
      <h2 className="font-medium text-muted-foreground text-sm uppercase tracking-wide">
        {title}
      </h2>
      <ul className="divide-y rounded-lg border">
        {groups.map((group) => (
          <StashRow
            key={group.ingredientId}
            group={group}
            loose={loose}
            highlighted={group.ingredientId === highlightIngredientId}
            {...actions}
          />
        ))}
      </ul>
    </section>
  )
}

const CHIP =
  'inline-flex h-7 cursor-pointer items-center gap-1 rounded-full border px-3 text-sm outline-none transition-colors hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 [&_svg]:size-3.5'

/**
 * An ingredient's packs as chips, packs of the same size merged
 * ("3 × 900 g"), with a trailing + to add another. A chip's menu edits or
 * removes one of its packs, the oldest. A line under them says when the
 * packs are never planned (#384).
 */
function StashRow({
  group,
  loose,
  highlighted,
  onAdd,
  onEdit,
  onDelete
}: RowActions & {
  group: StashGroup
  loose: boolean
  highlighted: boolean
}) {
  const { t } = useTranslation()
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
  const { ingredient, name, unused } = group
  const lowerName = name.toLocaleLowerCase('sv')
  return (
    <li
      ref={ref}
      aria-current={highlighted ? 'true' : undefined}
      className={cn(
        'flex flex-col gap-2 px-4 py-3 sm:flex-row sm:flex-wrap sm:items-center sm:gap-x-4',
        highlighted && 'rounded-lg bg-primary/5 ring-2 ring-primary'
      )}
    >
      <span className="truncate font-medium sm:w-44 sm:shrink-0">{name}</span>
      <div className="flex min-w-0 flex-wrap items-center gap-1.5 sm:flex-1">
        {sizeChips(group.packs).map((chip) => {
          const pack = chip.packs[0]
          const several = chip.packs.length > 1
          const size = formatSize(chip.size, ingredient)
          const removeTitle = t('freezer.confirmRemove.titlePack', {
            size,
            name: lowerName
          })
          return (
            <DropdownMenu key={`${chip.size}:${chip.heldAmount}`}>
              <DropdownMenuTrigger
                className={CHIP}
                aria-label={
                  t('freezer.stashRow.chipLabel', {
                    chip: chipLabel(chip, ingredient),
                    name: lowerName
                  }) +
                  (chip.heldAmount > 0
                    ? `, ${t('freezer.stashRow.inPlan')}`
                    : '')
                }
              >
                <span className="tabular-nums">
                  {chipLabel(chip, ingredient)}
                </span>
                {chip.heldAmount > 0 ? (
                  <span
                    className="text-muted-foreground"
                    title={t('freezer.stashRow.inPlanTitle', {
                      size: formatSize(chip.heldAmount, ingredient)
                    })}
                  >
                    {t('freezer.stashRow.inPlan')}
                  </span>
                ) : null}
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start">
                <DropdownMenuItem onSelect={() => onEdit(pack)}>
                  <PencilIcon />
                  {several ? t('freezer.stashRow.editOne') : t('common.edit')}
                </DropdownMenuItem>
                <DropdownMenuItem
                  onSelect={() => onDelete(pack, removeTitle)}
                  className="text-destructive focus:text-destructive [&_svg]:text-destructive"
                >
                  <Trash2Icon />
                  {several
                    ? t('freezer.stashRow.removeOne')
                    : t('common.remove')}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          )
        })}
        <button
          type="button"
          className={`${CHIP} border-dashed text-muted-foreground hover:text-foreground`}
          aria-label={
            loose
              ? t('freezer.stashRow.addBag', {
                  name: lowerName
                })
              : t('freezer.stashRow.addPack', {
                  name: lowerName
                })
          }
          onClick={() => onAdd(group.ingredientId)}
        >
          <PlusIcon />
        </button>
        {loose ? (
          <span className="ml-1 text-muted-foreground text-sm">
            {t('freezer.stashRow.total', {
              size: formatSize(group.total, ingredient)
            })}
          </span>
        ) : null}
      </div>
      {unused ? (
        <UnusedNote className="sm:w-full">
          {unusedIngredientText(unused)} <UnusedLink unused={unused} />
        </UnusedNote>
      ) : null}
    </li>
  )
}

/** Where to put it right: the unused side that has it, or a new recipe. */
function UnusedLink({ unused }: { unused: UnusedIngredient }) {
  const { t } = useTranslation()
  const [side] = unused.sides
  const className =
    'whitespace-nowrap rounded-sm font-medium underline underline-offset-4 outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50'
  return side ? (
    <Link
      to="/recipes/$recipeId"
      params={{
        recipeId: side.recipeId
      }}
      className={className}
    >
      {t('recipes.unused.openSide', {
        name: side.name
      })}
    </Link>
  ) : (
    <Link
      to="/recipes/new"
      className={className}
    >
      {t('recipes.unused.addRecipe')}
    </Link>
  )
}

/** The header's add button: a ready-made meal or an ingredient's packs. */
function AddMenu({
  onMeal,
  onPack
}: {
  onMeal: () => void
  onPack: () => void
}) {
  const { t } = useTranslation()
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button>
          <PlusIcon />
          {t('freezer.page.addToFreezer')}
          <ChevronDownIcon />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuItem onSelect={onMeal}>
          <ReadyMealIcon />
          {t('freezer.page.readyMeal')}
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={onPack}>
          <FrozenIcon />
          {t('freezer.page.ingredient')}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

type MealActions = {
  onAdd: (recipeId: string) => void
  onEdit: (meal: FreezerMeal) => void
  /** `title` is the confirm dialog's title. */
  onDelete: (meal: FreezerMeal, title: string) => void
}

/** Ready-made meals, one row per recipe, above the ingredients. */
function MealSection({
  groups,
  ...actions
}: MealActions & {
  groups: MealGroup[]
}) {
  const { t } = useTranslation()
  if (groups.length === 0) return null
  return (
    <section
      aria-label={t('freezer.page.mealsTitle')}
      className="grid gap-2"
    >
      <h2 className="font-medium text-muted-foreground text-sm uppercase tracking-wide">
        {t('freezer.page.mealsTitle')}
      </h2>
      <ul className="divide-y rounded-lg border">
        {groups.map((group) => (
          <MealRow
            key={group.recipeId}
            group={group}
            {...actions}
          />
        ))}
      </ul>
    </section>
  )
}

/** A plan day as "tor 3 dec". */
function dayLabel(day: string): string {
  return `${weekdayShort(day).toLowerCase()} ${formatDay(day)}`
}

/**
 * A recipe's total servings, then one chip per box (oldest first) with its
 * servings, and a trailing + to add another box. A chip's menu edits or
 * removes that box.
 */
function MealRow({
  group,
  onAdd,
  onEdit,
  onDelete
}: MealActions & {
  group: MealGroup
}) {
  const { t } = useTranslation()
  const lowerName = group.name.toLocaleLowerCase('sv')
  return (
    <li className="flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-center sm:gap-4">
      <div className="flex items-baseline justify-between gap-4 sm:contents">
        <span className="truncate font-medium sm:w-44 sm:shrink-0">
          {group.name}
        </span>
        <span className="shrink-0 sm:w-20">
          <span className="sr-only">{formatServings(group.total)}</span>
          <span aria-hidden>
            <span className="font-semibold text-lg tabular-nums">
              {group.total}
            </span>
            <span className="ml-1 text-muted-foreground text-sm">
              {t('freezer.servingsShort')}
            </span>
          </span>
        </span>
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        {group.meals.map((meal) => {
          // A box a dinner in the plan will freeze (#71): it follows its
          // dinner, so it can't be edited or removed here.
          const servings = formatServings(meal.servings)
          if (meal.plannedFrom) {
            const frozenOn = dayLabel(meal.plannedFrom)
            // A box of a day that has passed stays listed until the
            // dinner is booked (#20): it isn't "freezing" any more.
            const cooked = meal.plannedFrom < today()
            const text = meal.plannedFor
              ? t(
                  cooked
                    ? 'freezer.mealRow.boxCookedPlanned'
                    : 'freezer.mealRow.boxFreezingPlanned',
                  {
                    servings,
                    name: lowerName,
                    frozenOn,
                    plannedFor: dayLabel(meal.plannedFor)
                  }
                )
              : t(
                  cooked
                    ? 'freezer.mealRow.boxCooked'
                    : 'freezer.mealRow.boxFreezing',
                  {
                    servings,
                    name: lowerName,
                    frozenOn
                  }
                )
            return (
              <span
                key={meal.id}
                className={`${CHIP} border-dashed`}
                title={
                  meal.plannedFor
                    ? t(
                        cooked
                          ? 'freezer.mealRow.boxCookedPlannedTitle'
                          : 'freezer.mealRow.boxFreezingPlannedTitle',
                        {
                          frozenOn,
                          plannedFor: dayLabel(meal.plannedFor)
                        }
                      )
                    : t(
                        cooked
                          ? 'freezer.mealRow.boxCookedTitle'
                          : 'freezer.mealRow.boxFreezingTitle',
                        {
                          frozenOn
                        }
                      )
                }
              >
                <SnowflakeIcon className="text-sky-600 dark:text-sky-400" />
                <span className="tabular-nums">{meal.servings}</span>
                <span className="sr-only">{text}</span>
              </span>
            )
          }
          // A box a leftovers day reserved (#61) stays here until eaten.
          const plannedFor = meal.plannedFor
            ? dayLabel(meal.plannedFor)
            : undefined
          const label = plannedFor
            ? t('freezer.mealRow.boxPlanned', {
                servings,
                name: lowerName,
                plannedFor
              })
            : t('freezer.mealRow.box', {
                servings,
                name: lowerName
              })
          // A reserved box follows the day that eats it, so it can't be
          // edited or removed here: take it off the day first (#240).
          if (plannedFor) {
            return (
              <span
                key={meal.id}
                className="inline-flex h-7 items-center gap-1 rounded-full border border-sky-500/50 bg-sky-500/10 px-3 text-sky-800 text-sm dark:text-sky-200 [&_svg]:size-3.5"
                title={t('freezer.mealRow.boxPlannedTitle', {
                  plannedFor
                })}
              >
                <CalendarCheckIcon className="text-sky-700 dark:text-sky-300" />
                <span className="tabular-nums">{meal.servings}</span>
                <span
                  aria-hidden="true"
                  className="tabular-nums"
                >
                  · {plannedFor}
                </span>
                <span className="sr-only">{label}</span>
              </span>
            )
          }
          return (
            <DropdownMenu key={meal.id}>
              <DropdownMenuTrigger
                className={CHIP}
                aria-label={label}
              >
                <BoxIcon className="text-muted-foreground" />
                <span className="tabular-nums">{meal.servings}</span>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start">
                <DropdownMenuItem onSelect={() => onEdit(meal)}>
                  <PencilIcon />
                  {t('common.edit')}
                </DropdownMenuItem>
                <DropdownMenuItem
                  onSelect={() =>
                    onDelete(
                      meal,
                      t('freezer.confirmRemove.titleMeal', {
                        servings,
                        name: lowerName
                      })
                    )
                  }
                  className="text-destructive focus:text-destructive [&_svg]:text-destructive"
                >
                  <Trash2Icon />
                  {t('common.remove')}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          )
        })}
        <button
          type="button"
          className={`${CHIP} border-dashed text-muted-foreground hover:text-foreground`}
          aria-label={t('freezer.mealRow.addBox', {
            name: lowerName
          })}
          onClick={() => onAdd(group.recipeId)}
        >
          <PlusIcon />
        </button>
      </div>
    </li>
  )
}
