import { useQuery } from '@tanstack/react-query'
import {
  BoxIcon,
  CalendarCheckIcon,
  ChevronDownIcon,
  PencilIcon,
  PlusIcon,
  SnowflakeIcon,
  Trash2Icon
} from 'lucide-react'
import { useState } from 'react'
import { ConfirmDialog } from '@/components/dialog/ConfirmDialog'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger
} from '@/components/ui/dropdown-menu'
import { ingredientsQueryOptions } from '@/features/ingredients/api'
import { FrozenIcon } from '@/features/ingredients/icons'
import { formatDay, weekdayShort } from '@/features/plan/dates'
import { recipesQueryOptions } from '@/features/recipes/api'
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
      label: string
    }
  | {
      kind: 'meal'
      meal: FreezerMeal
      label: string
    }

/**
 * The Freezer Stash: ready-made meals grouped per recipe first, then every
 * pack grouped per ingredient.
 */
export function FreezerPage() {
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
  const askDelete = (pack: FreezerPack, label: string) => {
    removePack.reset()
    setDeleting({
      kind: 'pack',
      pack,
      label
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
  const askDeleteMeal = (meal: FreezerMeal, label: string) => {
    removeMeal.reset()
    setDeleting({
      kind: 'meal',
      meal,
      label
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
          Frysen
        </h1>
        <AddMenu
          onMeal={() => openNewMeal()}
          onPack={() => openNew()}
        />
      </div>

      {queries.some((q) => q.isPending) ? (
        <p className="text-muted-foreground">Laddar frysen…</p>
      ) : queries.some((q) => q.isError) ? (
        <div
          role="alert"
          className="grid justify-items-start gap-3"
        >
          <p>Det gick inte att hämta frysen.</p>
          <Button
            variant="outline"
            onClick={() => {
              for (const query of queries) {
                if (query.isError) void query.refetch()
              }
            }}
          >
            Försök igen
          </Button>
        </div>
      ) : groups.length === 0 && mealGroups.length === 0 ? (
        <div className="grid justify-items-start gap-3 rounded-lg border border-dashed p-6">
          <p className="font-medium">Frysen är tom</p>
          <p className="text-muted-foreground text-sm">
            Lägg in färdiga rätter och det ni har av ingredienser, en i taget
            eller flera lika stora på en gång. Planeringen använder det som
            finns här.
          </p>
          <div className="flex flex-wrap gap-2">
            <Button
              variant="outline"
              onClick={() => openNewMeal()}
            >
              <ReadyMealIcon />
              Färdig rätt
            </Button>
            <Button
              variant="outline"
              onClick={() => openNew()}
            >
              <FrozenIcon />
              Ingrediens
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
            title="Hela förpackningar"
            groups={groups.filter((g) => !isLoose(g))}
            onAdd={openNew}
            onEdit={openEdit}
            onDelete={askDelete}
          />
          <StashSection
            title="Lösvikt"
            loose
            groups={groups.filter(isLoose)}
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
        title={`Ta bort ${deleting?.label ?? 'förpackningen'}?`}
        description={
          deleting?.kind === 'meal'
            ? 'Lådan tas bort från frysen. Det går inte att ångra.'
            : 'Förpackningen tas bort från frysen. Det går inte att ångra.'
        }
        confirmLabel="Ta bort"
        pendingLabel="Tar bort…"
        destructive
        pending={remove.isPending}
        error={
          remove.isError
            ? `Det gick inte att ta bort ${deleting?.kind === 'meal' ? 'lådan' : 'förpackningen'}. Försök igen.`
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
  onDelete: (pack: FreezerPack, label: string) => void
}

/** Whole packs or loose items: one row per ingredient. Hidden when empty. */
function StashSection({
  title,
  loose = false,
  groups,
  ...actions
}: RowActions & {
  title: string
  /** Loose rows also show the total, since bags are used a bit at a time. */
  loose?: boolean
  groups: StashGroup[]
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
 * removes one of its packs, the oldest.
 */
function StashRow({
  group,
  loose,
  onAdd,
  onEdit,
  onDelete
}: RowActions & {
  group: StashGroup
  loose: boolean
}) {
  const { ingredient, name } = group
  const lowerName = name.toLocaleLowerCase('sv')
  return (
    <li className="flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-center sm:gap-4">
      <span className="truncate font-medium sm:w-44 sm:shrink-0">{name}</span>
      <div className="flex flex-wrap items-center gap-1.5">
        {sizeChips(group.packs).map((chip) => {
          const pack = chip.packs[0]
          const several = chip.packs.length > 1
          const size = formatSize(chip.size, ingredient)
          const label = `${size} ${lowerName}`
          return (
            <DropdownMenu key={chip.size}>
              <DropdownMenuTrigger
                className={CHIP}
                aria-label={`${chipLabel(chip, ingredient)} ${lowerName}`}
              >
                <span className="tabular-nums">
                  {chipLabel(chip, ingredient)}
                </span>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start">
                <DropdownMenuItem onSelect={() => onEdit(pack)}>
                  <PencilIcon />
                  {several ? 'Redigera en' : 'Redigera'}
                </DropdownMenuItem>
                <DropdownMenuItem
                  onSelect={() => onDelete(pack, label)}
                  className="text-destructive focus:text-destructive [&_svg]:text-destructive"
                >
                  <Trash2Icon />
                  {several ? 'Ta bort en' : 'Ta bort'}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          )
        })}
        <button
          type="button"
          className={`${CHIP} border-dashed text-muted-foreground hover:text-foreground`}
          aria-label={`Lägg till ${loose ? 'påse' : 'förpackning'} av ${lowerName}`}
          onClick={() => onAdd(group.ingredientId)}
        >
          <PlusIcon />
        </button>
        {loose ? (
          <span className="ml-1 text-muted-foreground text-sm">
            · {formatSize(group.total, ingredient)} totalt
          </span>
        ) : null}
      </div>
    </li>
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
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button>
          <PlusIcon />
          Lägg i frysen
          <ChevronDownIcon />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuItem onSelect={onMeal}>
          <ReadyMealIcon />
          Färdig rätt
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={onPack}>
          <FrozenIcon />
          Ingrediens
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

type MealActions = {
  onAdd: (recipeId: string) => void
  onEdit: (meal: FreezerMeal) => void
  onDelete: (meal: FreezerMeal, label: string) => void
}

const MEALS_TITLE = 'Färdiga rätter'

/** Ready-made meals, one row per recipe, above the ingredients. */
function MealSection({
  groups,
  ...actions
}: MealActions & {
  groups: MealGroup[]
}) {
  if (groups.length === 0) return null
  return (
    <section
      aria-label={MEALS_TITLE}
      className="grid gap-2"
    >
      <h2 className="font-medium text-muted-foreground text-sm uppercase tracking-wide">
        {MEALS_TITLE}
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
            <span className="ml-1 text-muted-foreground text-sm">port.</span>
          </span>
        </span>
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        {group.meals.map((meal) => {
          // A box a dinner in the plan will freeze (#71): it follows its
          // dinner, so it can't be edited or removed here.
          if (meal.plannedFrom) {
            const frozen = `fryses in ${weekdayShort(meal.plannedFrom).toLowerCase()} ${formatDay(meal.plannedFrom)}`
            const eaten = meal.plannedFor
              ? `, planerad ${weekdayShort(meal.plannedFor).toLowerCase()} ${formatDay(meal.plannedFor)}`
              : ''
            const text = `Låda med ${formatServings(meal.servings)} ${lowerName}, ${frozen}${eaten}`
            return (
              <span
                key={meal.id}
                className={`${CHIP} border-dashed`}
                title={`Låda som ${frozen}${eaten}`}
              >
                <SnowflakeIcon className="text-sky-600 dark:text-sky-400" />
                <span className="tabular-nums">{meal.servings}</span>
                <span className="sr-only">{text}</span>
              </span>
            )
          }
          // A box a leftovers day reserved (#61) stays here until eaten.
          const planned = meal.plannedFor
            ? `planerad ${weekdayShort(meal.plannedFor).toLowerCase()} ${formatDay(meal.plannedFor)}`
            : undefined
          const label = `Låda med ${formatServings(meal.servings)} ${lowerName}${planned ? `, ${planned}` : ''}`
          return (
            <DropdownMenu key={meal.id}>
              <DropdownMenuTrigger
                className={CHIP}
                aria-label={label}
                title={planned ? `Låda ${planned}` : undefined}
              >
                {planned ? (
                  <CalendarCheckIcon className="text-primary" />
                ) : (
                  <BoxIcon className="text-muted-foreground" />
                )}
                <span className="tabular-nums">{meal.servings}</span>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start">
                <DropdownMenuItem onSelect={() => onEdit(meal)}>
                  <PencilIcon />
                  Redigera
                </DropdownMenuItem>
                <DropdownMenuItem
                  onSelect={() =>
                    onDelete(
                      meal,
                      `lådan med ${formatServings(meal.servings)} ${lowerName}`
                    )
                  }
                  className="text-destructive focus:text-destructive [&_svg]:text-destructive"
                >
                  <Trash2Icon />
                  Ta bort
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          )
        })}
        <button
          type="button"
          className={`${CHIP} border-dashed text-muted-foreground hover:text-foreground`}
          aria-label={`Lägg till låda med ${lowerName}`}
          onClick={() => onAdd(group.recipeId)}
        >
          <PlusIcon />
        </button>
      </div>
    </li>
  )
}
