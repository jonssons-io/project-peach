import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import {
  ArrowLeftIcon,
  ClockIcon,
  EllipsisVerticalIcon,
  ExternalLinkIcon,
  HeartIcon,
  PencilIcon,
  Trash2Icon,
  XIcon
} from 'lucide-react'
import { type ReactNode, useId, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { offlineSaveMessage } from '@/api/offline'
import { ConfirmDialog } from '@/components/dialog/ConfirmDialog'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger
} from '@/components/ui/dropdown-menu'
import { MealDrawer } from '@/features/freezer/MealDrawer'
import {
  type Ingredient,
  ingredientsQueryOptions,
  type ProteinFamily,
  proteinFamiliesQueryOptions
} from '@/features/ingredients/api'
import { FrozenIcon } from '@/features/ingredients/icons'
import {
  type Recipe,
  type RecipeDraft,
  recipeQueryOptions,
  recipesQueryOptions,
  useDeleteRecipe,
  useSaveRecipe
} from './api'
import { cookingTime, recipeDeleteErrorMessage } from './labels'
import { recipeProtein } from './protein'
import {
  FavouriteIcon,
  RecipeProteinInfo,
  RecipeTagIcons,
  SpecialTagChips
} from './RecipeDetails'
import { RecipeEditor } from './RecipeEditor'
import { SERVINGS_LIMITS } from './RecipeForm'
import { SideList } from './SideList'
import { formatAmount, formatServingCount, scaleAmount } from './scale'
import { canBeSaved } from './sides'
import { UnusedNote } from './UnusedNote'

type FrameProps = {
  title: ReactNode
  /** Buttons before the close button, e.g. edit and delete. */
  actions?: ReactNode
  onClose: () => void
  children: ReactNode
}

/**
 * The pane's card: a header with the title, actions and a close button, and
 * a body that fills the rest. On phones the pane is full screen and closes
 * with a back arrow; beside the list it closes with an X.
 */
function PaneFrame({ title, actions, onClose, children }: FrameProps) {
  const { t } = useTranslation()
  return (
    <div className="flex h-full min-h-0 flex-col bg-background lg:rounded-lg lg:border">
      <div className="flex shrink-0 items-stretch gap-2 border-b p-2 lg:pl-4">
        <span className="flex items-center lg:hidden">
          <Button
            variant="ghost"
            size="icon"
            aria-label={t('recipes.pane.backToRecipes')}
            onClick={onClose}
          >
            <ArrowLeftIcon />
          </Button>
        </span>
        <div className="flex min-w-0 flex-1 items-center">{title}</div>
        <span className="flex items-center gap-1">
          {actions}
          <Button
            variant="ghost"
            size="icon"
            aria-label={t('common.close')}
            className="hidden lg:inline-flex"
            onClick={onClose}
          >
            <XIcon />
          </Button>
        </span>
      </div>
      <div className="flex min-h-0 flex-1 flex-col">{children}</div>
    </div>
  )
}

type RecipePaneProps = {
  recipeId: string
  editing: boolean
  onEdit: () => void
  onStopEditing: () => void
  onClose: () => void
}

/**
 * One recipe in the pane: its amounts worked out for the chosen servings,
 * with buttons to edit it in place and to delete it.
 */
export function RecipePane({
  recipeId,
  editing,
  onEdit,
  onStopEditing,
  onClose
}: RecipePaneProps) {
  const { t } = useTranslation()
  const recipe = useQuery(recipeQueryOptions(recipeId))
  const ingredients = useQuery(ingredientsQueryOptions())
  // Only for the protein families: the recipe shows without them.
  const families = useQuery(proteinFamiliesQueryOptions())
  // Only to name side recipes.
  const recipes = useQuery(recipesQueryOptions())
  const [deleting, setDeleting] = useState(false)
  const [freezing, setFreezing] = useState(false)
  // Set when the heart had to open the form instead (#387).
  const [pendingFavourite, setPendingFavourite] = useState<boolean>()
  // Forgotten when the form closes, whether by saving, cancelling or going back.
  const [wasEditing, setWasEditing] = useState(editing)
  if (editing !== wasEditing) {
    setWasEditing(editing)
    if (!editing) setPendingFavourite(undefined)
  }
  const remove = useDeleteRecipe()

  const startDelete = () => {
    remove.reset()
    setDeleting(true)
  }

  if (recipe.isPending || ingredients.isPending) {
    return (
      <PaneFrame
        title={<span className="sr-only">{t('recipes.pane.hiddenTitle')}</span>}
        onClose={onClose}
      >
        <p className="p-4 text-muted-foreground text-sm">
          {t('recipes.pane.loading')}
        </p>
      </PaneFrame>
    )
  }

  if (recipe.isError || ingredients.isError) {
    return (
      <PaneFrame
        title={<span className="sr-only">{t('recipes.pane.hiddenTitle')}</span>}
        onClose={onClose}
      >
        <div
          role="alert"
          className="grid justify-items-start gap-3 p-4 text-sm"
        >
          <p>{t('recipes.pane.loadFailed')}</p>
          <Button
            variant="outline"
            onClick={() => {
              void recipe.refetch()
              void ingredients.refetch()
            }}
          >
            {t('common.retry')}
          </Button>
        </div>
      </PaneFrame>
    )
  }

  if (editing) {
    return (
      <EditRecipePane
        recipe={recipe.data}
        pendingFavourite={pendingFavourite}
        onStopEditing={onStopEditing}
        onClose={onClose}
      />
    )
  }

  return (
    <PaneFrame
      title={
        <span className="flex min-w-0 items-stretch gap-3">
          <span className="flex min-w-0 items-center">
            <h2 className="truncate font-semibold text-xl">
              {recipe.data.name}
            </h2>
          </span>
          <RecipeTagIcons
            recipe={recipe.data}
            large
          />
          <SpecialTagChips tags={recipe.data.specialTags} />
        </span>
      }
      actions={
        <>
          <FavouriteToggle
            recipe={recipe.data}
            onAmountMissing={(favourite) => {
              setPendingFavourite(favourite)
              onEdit()
            }}
          />
          {/* Phones: one menu, to leave room for the name. */}
          <span className="lg:hidden">
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={t('recipes.pane.moreActions')}
                >
                  <EllipsisVerticalIcon />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                {recipe.data.freezable ? (
                  <DropdownMenuItem onSelect={() => setFreezing(true)}>
                    <FrozenIcon />
                    {t('recipes.pane.freeze')}
                  </DropdownMenuItem>
                ) : null}
                <DropdownMenuItem onSelect={onEdit}>
                  <PencilIcon />
                  {t('common.edit')}
                </DropdownMenuItem>
                <DropdownMenuItem
                  onSelect={startDelete}
                  className="text-destructive focus:text-destructive [&_svg]:text-destructive"
                >
                  <Trash2Icon />
                  {t('common.remove')}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </span>
          {recipe.data.freezable ? (
            <Button
              variant="ghost"
              size="icon"
              aria-label={t('recipes.pane.freezeLabel')}
              title={t('recipes.pane.freeze')}
              className="hidden lg:inline-flex"
              onClick={() => setFreezing(true)}
            >
              <FrozenIcon />
            </Button>
          ) : null}
          <Button
            variant="ghost"
            size="icon"
            aria-label={t('recipes.pane.editRecipe')}
            title={t('common.edit')}
            className="hidden lg:inline-flex"
            onClick={onEdit}
          >
            <PencilIcon />
          </Button>
          <Button
            variant="ghost"
            size="icon"
            aria-label={t('recipes.pane.removeRecipe')}
            title={t('common.remove')}
            className="hidden lg:inline-flex"
            onClick={startDelete}
          >
            <Trash2Icon />
          </Button>
        </>
      }
      onClose={onClose}
    >
      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        <RecipeView
          // A saved change to the base servings starts the view over.
          key={recipe.data.servings}
          recipe={recipe.data}
          ingredients={ingredients.data}
          families={families.data ?? []}
          recipes={recipes.data ?? []}
        />
      </div>

      <MealDrawer
        open={freezing}
        onOpenChange={setFreezing}
        recipeId={recipe.data.id}
      />

      <ConfirmDialog
        open={deleting}
        onOpenChange={setDeleting}
        title={t('recipes.deleteDialog.title', {
          name: recipe.data.name
        })}
        description={t('recipes.deleteDialog.description')}
        confirmLabel={t('common.remove')}
        pendingLabel={t('recipes.deleteDialog.pending')}
        destructive
        pending={remove.isPending}
        error={
          remove.isError
            ? recipeDeleteErrorMessage(remove.error, recipe.data.name)
            : undefined
        }
        onConfirm={() =>
          remove.mutate(recipe.data, {
            onSuccess: () => {
              setDeleting(false)
              onClose()
            }
          })
        }
      />
    </PaneFrame>
  )
}

/**
 * Hearts or un-hearts the recipe at once (#327). It shows the new state while
 * it saves, and goes back, saying so, if the save fails.
 */
function FavouriteToggle({
  recipe,
  onAmountMissing
}: {
  recipe: Recipe
  /**
   * Called instead of saving when a side has no amount: the whole recipe is
   * saved with the heart, and that needs one (#387).
   */
  onAmountMissing: (favourite: boolean) => void
}) {
  const { t } = useTranslation()
  const save = useSaveRecipe()
  const favourite =
    (save.isPending ? save.variables.input.favourite : recipe.favourite) ??
    false
  return (
    <>
      {save.isError ? (
        <span
          role="alert"
          className="text-destructive text-xs"
        >
          {offlineSaveMessage(save.error) ?? t('recipes.pane.favouriteFailed')}
        </span>
      ) : null}
      <Button
        variant="ghost"
        size="icon"
        aria-label={t('recipes.pane.favourite')}
        aria-pressed={favourite}
        title={t('recipes.pane.favourite')}
        // Not `disabled`, which would drop the keyboard focus.
        aria-disabled={save.isPending}
        onClick={() => {
          if (save.isPending) return
          const { id, unused: _, sides, ...input } = recipe
          if (!sides.every(canBeSaved)) {
            onAmountMissing(!recipe.favourite)
            return
          }
          save.mutate({
            id,
            input: {
              ...input,
              sides,
              favourite: !recipe.favourite
            }
          })
        }}
      >
        {favourite ? <FavouriteIcon /> : <HeartIcon />}
      </Button>
    </>
  )
}

/**
 * The form's title. It wraps to a second line, so a long name isn't cut off
 * right after the start on a phone.
 */
function FormTitle({ children }: { children: ReactNode }) {
  return (
    <h2 className="line-clamp-2 min-w-0 break-words font-semibold leading-tight">
      {children}
    </h2>
  )
}

/** The recipe being edited in place, named in the title in every step. */
function EditRecipePane({
  recipe,
  pendingFavourite,
  onStopEditing,
  onClose
}: {
  recipe: Recipe
  /** See RecipeForm. */
  pendingFavourite?: boolean
  onStopEditing: () => void
  onClose: () => void
}) {
  const { t } = useTranslation()
  const [typedName, setTypedName] = useState(recipe.name)
  const name = typedName.trim()
  return (
    <PaneFrame
      title={
        <FormTitle>
          {name
            ? t('recipes.pane.titleEditNamed', {
                name
              })
            : t('recipes.pane.titleEdit')}
        </FormTitle>
      }
      onClose={onClose}
    >
      <RecipeEditor
        recipe={recipe}
        pendingFavourite={pendingFavourite}
        onNameChange={setTypedName}
        onCancel={onStopEditing}
        onSaved={onStopEditing}
      />
    </PaneFrame>
  )
}

/** A new recipe in the pane: the empty form, in edit mode from the start. */
export function NewRecipePane({
  draft,
  onClose,
  onCreated
}: {
  /** A recipe read from a link, to review instead of an empty form (#249). */
  draft?: RecipeDraft
  onClose: () => void
  onCreated: (recipe: Recipe) => void
}) {
  const { t } = useTranslation()
  const [typedName, setTypedName] = useState(draft?.name ?? '')
  const name = typedName.trim()
  return (
    <PaneFrame
      title={
        <FormTitle>
          {name
            ? t('recipes.pane.titleNewNamed', {
                name
              })
            : t('recipes.pane.titleNew')}
        </FormTitle>
      }
      onClose={onClose}
    >
      <RecipeEditor
        draft={draft}
        onNameChange={setTypedName}
        onCancel={onClose}
        onSaved={onCreated}
      />
    </PaneFrame>
  )
}

/**
 * The recipe's protein, servings, time, ingredients, sides and
 * instructions.
 */
export function RecipeView({
  recipe,
  ingredients,
  families,
  recipes = [],
  initialServings,
  onOpenRecipe
}: {
  recipe: Recipe
  ingredients: Ingredient[]
  families: ProteinFamily[]
  /** To name the side recipes, and a side's mains. */
  recipes?: Recipe[]
  /** Servings to show the amounts for at first, e.g. a plan day's. */
  initialServings?: number
  /**
   * Opens a side recipe, or a side's main, in place instead of going to its
   * page. A side comes with the servings that go with this recipe's.
   */
  onOpenRecipe?: (recipeId: string, servings?: number) => void
}) {
  const { t } = useTranslation()
  const servingsId = useId()
  // A side's mains: the recipes that list it as a side, A–Ö.
  const mains = recipe.isSide
    ? recipes
        .filter((main) =>
          main.sides.some(
            (side) => side.kind === 'recipe' && side.recipeId === recipe.id
          )
        )
        .sort((a, b) => a.name.localeCompare(b.name, 'sv'))
    : []
  const [servings, setServings] = useState(initialServings ?? recipe.servings)

  const options = Array.from(
    {
      length: Math.max(
        SERVINGS_LIMITS.max,
        recipe.servings,
        Math.floor(servings)
      )
    },
    (_, i) => i + 1
  )
  // A side opened from its main may be for 6,7 servings (#338).
  if (initialServings && !options.includes(initialServings)) {
    options.push(initialServings)
    options.sort((x, y) => x - y)
  }

  return (
    <article className="grid gap-6">
      <RecipeProteinInfo
        protein={recipeProtein(recipe, ingredients, families)}
      />

      {/* Each item is as tall as the row (the select), its content centred. */}
      <div className="flex flex-wrap items-stretch gap-x-6 gap-y-2 text-sm">
        <div className="flex items-center gap-2">
          <select
            id={servingsId}
            className="h-9 cursor-pointer rounded-md border border-input bg-transparent pr-2 pl-3 font-medium text-base shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 md:text-sm dark:bg-input/30"
            value={servings}
            onChange={(event) => setServings(Number(event.target.value))}
          >
            {options.map((n) => (
              <option
                key={n}
                value={n}
              >
                {formatServingCount(n)}
              </option>
            ))}
          </select>
          <label htmlFor={servingsId}>{t('recipes.view.servingsLabel')}</label>
          {servings !== recipe.servings ? (
            <Button
              variant="ghost"
              size="sm"
              className="text-muted-foreground"
              onClick={() => setServings(recipe.servings)}
            >
              {t('recipes.view.backToServings', {
                servings: recipe.servings
              })}
            </Button>
          ) : null}
        </div>
        <span className="flex items-center gap-1.5 text-muted-foreground">
          <ClockIcon
            aria-hidden
            className="size-4"
          />
          {cookingTime(recipe.cookingMinutes)}
        </span>
      </div>

      <section
        aria-labelledby={`${servingsId}-ingredients`}
        className="grid gap-2"
      >
        <h3
          id={`${servingsId}-ingredients`}
          className="font-medium text-muted-foreground text-sm uppercase tracking-wide"
        >
          {t('recipes.view.ingredients')}
        </h3>
        <ul
          className="divide-y rounded-lg border"
          aria-live="polite"
        >
          {recipe.lines.map((line) => {
            const ingredient = ingredients.find(
              (i) => i.id === line.ingredientId
            )
            return (
              <li
                key={line.ingredientId}
                className="flex items-baseline justify-between gap-4 px-4 py-2.5"
              >
                <span className={ingredient ? undefined : 'italic'}>
                  {ingredient?.name ?? t('recipes.unknownIngredient')}
                </span>
                <span className="shrink-0 text-right tabular-nums">
                  {ingredient
                    ? formatAmount(
                        scaleAmount(line.amount, recipe.servings, servings),
                        ingredient.baseUnit
                      )
                    : null}
                </span>
              </li>
            )
          })}
        </ul>
      </section>

      <SideList
        id={`${servingsId}-sides`}
        title={t('recipes.view.sides')}
        sides={recipe.sides.filter((side) => side.always)}
        recipe={recipe}
        servings={servings}
        ingredients={ingredients}
        recipes={recipes}
        onOpenRecipe={onOpenRecipe}
      />
      <SideList
        id={`${servingsId}-varied-sides`}
        title={t('recipes.view.variedSides')}
        sides={recipe.sides.filter((side) => !side.always)}
        recipe={recipe}
        servings={servings}
        ingredients={ingredients}
        recipes={recipes}
        onOpenRecipe={onOpenRecipe}
      />

      {recipe.isSide ? (
        <section
          aria-labelledby={`${servingsId}-mains`}
          className="grid gap-2"
        >
          <h3
            id={`${servingsId}-mains`}
            className="font-medium text-muted-foreground text-sm uppercase tracking-wide"
          >
            {t('recipes.view.sideFor')}
          </h3>
          {mains.length > 0 ? (
            <ul className="flex flex-wrap gap-1.5">
              {mains.map((main) => {
                const chip =
                  'inline-flex items-center gap-1.5 rounded-full border bg-secondary px-3 py-1 text-secondary-foreground text-sm outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50'
                return (
                  <li key={main.id}>
                    {onOpenRecipe ? (
                      <button
                        type="button"
                        onClick={() => onOpenRecipe(main.id)}
                        className={`${chip} cursor-pointer`}
                      >
                        {main.name}
                      </button>
                    ) : (
                      <Link
                        to="/recipes/$recipeId"
                        params={{
                          recipeId: main.id
                        }}
                        className={chip}
                      >
                        {main.name}
                      </Link>
                    )}
                  </li>
                )
              })}
            </ul>
          ) : recipe.unused ? (
            <UnusedNote>{t('recipes.view.noMains')}</UnusedNote>
          ) : null}
        </section>
      ) : null}

      {recipe.instructions ? (
        <section className="grid gap-2">
          <h3 className="font-medium text-muted-foreground text-sm uppercase tracking-wide">
            {t('recipes.view.instructions')}
          </h3>
          <p className="whitespace-pre-line">{recipe.instructions}</p>
        </section>
      ) : null}

      {recipe.sourceUrl ? (
        <a
          href={recipe.sourceUrl}
          target="_blank"
          rel="noreferrer"
          className="flex items-center gap-1.5 justify-self-start text-sm underline-offset-4 hover:underline"
        >
          <ExternalLinkIcon className="size-4" />
          {t('recipes.view.source')}
        </a>
      ) : null}
    </article>
  )
}
