import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import {
  ArrowLeftIcon,
  ClockIcon,
  EllipsisVerticalIcon,
  ExternalLinkIcon,
  PencilIcon,
  Trash2Icon,
  XIcon
} from 'lucide-react'
import { type ReactNode, useId, useState } from 'react'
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
  recipeQueryOptions,
  recipesQueryOptions,
  sideKey,
  useDeleteRecipe
} from './api'
import { recipeDeleteErrorMessage } from './labels'
import { recipeProtein } from './protein'
import {
  RecipeProteinInfo,
  RecipeTagIcons,
  SideIcon,
  SpecialTagChips
} from './RecipeDetails'
import { RecipeEditor } from './RecipeEditor'
import { SERVINGS_LIMITS } from './RecipeForm'
import { sideName } from './SidePicker'
import { formatAmount, scaleAmount } from './scale'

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
  return (
    <div className="flex h-full min-h-0 flex-col bg-background lg:rounded-lg lg:border">
      <div className="flex shrink-0 items-stretch gap-2 border-b p-2 lg:pl-4">
        <span className="flex items-center lg:hidden">
          <Button
            variant="ghost"
            size="icon"
            aria-label="Tillbaka till recepten"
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
            aria-label="Stäng"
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
  const recipe = useQuery(recipeQueryOptions(recipeId))
  const ingredients = useQuery(ingredientsQueryOptions())
  // Only for the protein families: the recipe shows without them.
  const families = useQuery(proteinFamiliesQueryOptions())
  // Only to name side recipes.
  const recipes = useQuery(recipesQueryOptions())
  const [deleting, setDeleting] = useState(false)
  const [freezing, setFreezing] = useState(false)
  const remove = useDeleteRecipe()

  const startDelete = () => {
    remove.reset()
    setDeleting(true)
  }

  if (recipe.isPending || ingredients.isPending) {
    return (
      <PaneFrame
        title={<span className="sr-only">Recept</span>}
        onClose={onClose}
      >
        <p className="p-4 text-muted-foreground text-sm">Laddar receptet…</p>
      </PaneFrame>
    )
  }

  if (recipe.isError || ingredients.isError) {
    return (
      <PaneFrame
        title={<span className="sr-only">Recept</span>}
        onClose={onClose}
      >
        <div
          role="alert"
          className="grid justify-items-start gap-3 p-4 text-sm"
        >
          <p>Det gick inte att hämta receptet.</p>
          <Button
            variant="outline"
            onClick={() => {
              void recipe.refetch()
              void ingredients.refetch()
            }}
          >
            Försök igen
          </Button>
        </div>
      </PaneFrame>
    )
  }

  if (editing) {
    return (
      <PaneFrame
        title={<h2 className="truncate font-semibold">Redigera recept</h2>}
        onClose={onClose}
      >
        <RecipeEditor
          recipe={recipe.data}
          onCancel={onStopEditing}
          onSaved={onStopEditing}
        />
      </PaneFrame>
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
          {/* Phones: one menu, to leave room for the name. */}
          <span className="lg:hidden">
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label="Fler val för receptet"
                >
                  <EllipsisVerticalIcon />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                {recipe.data.freezable ? (
                  <DropdownMenuItem onSelect={() => setFreezing(true)}>
                    <FrozenIcon />
                    Lägg i frysen
                  </DropdownMenuItem>
                ) : null}
                <DropdownMenuItem onSelect={onEdit}>
                  <PencilIcon />
                  Redigera
                </DropdownMenuItem>
                <DropdownMenuItem
                  onSelect={startDelete}
                  className="text-destructive focus:text-destructive [&_svg]:text-destructive"
                >
                  <Trash2Icon />
                  Ta bort
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </span>
          {recipe.data.freezable ? (
            <Button
              variant="ghost"
              size="icon"
              aria-label="Lägg receptet i frysen som färdig rätt"
              title="Lägg i frysen"
              className="hidden lg:inline-flex"
              onClick={() => setFreezing(true)}
            >
              <FrozenIcon />
            </Button>
          ) : null}
          <Button
            variant="ghost"
            size="icon"
            aria-label="Redigera receptet"
            title="Redigera"
            className="hidden lg:inline-flex"
            onClick={onEdit}
          >
            <PencilIcon />
          </Button>
          <Button
            variant="ghost"
            size="icon"
            aria-label="Ta bort receptet"
            title="Ta bort"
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
        title={`Ta bort ${recipe.data.name}?`}
        description="Receptet tas bort för hela hushållet, och planerade middagar med det från i dag tas bort ur planen. Det går inte att ångra."
        confirmLabel="Ta bort"
        pendingLabel="Tar bort…"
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

/** A new recipe in the pane: the empty form, in edit mode from the start. */
export function NewRecipePane({
  onClose,
  onCreated
}: {
  onClose: () => void
  onCreated: (recipe: Recipe) => void
}) {
  return (
    <PaneFrame
      title={<h2 className="truncate font-semibold">Nytt recept</h2>}
      onClose={onClose}
    >
      <RecipeEditor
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
   * page.
   */
  onOpenRecipe?: (recipeId: string) => void
}) {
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
      length: Math.max(SERVINGS_LIMITS.max, recipe.servings, servings)
    },
    (_, i) => i + 1
  )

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
                {n}
              </option>
            ))}
          </select>
          <label htmlFor={servingsId}>portioner</label>
          {servings !== recipe.servings ? (
            <Button
              variant="ghost"
              size="sm"
              className="text-muted-foreground"
              onClick={() => setServings(recipe.servings)}
            >
              Tillbaka till {recipe.servings}
            </Button>
          ) : null}
        </div>
        <span className="flex items-center gap-1.5 text-muted-foreground">
          <ClockIcon
            aria-hidden
            className="size-4"
          />
          {recipe.cookingMinutes} min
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
          Ingredienser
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
                  {ingredient?.name ?? 'Okänd ingrediens'}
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

      {recipe.sides.length > 0 ? (
        <section
          aria-labelledby={`${servingsId}-sides`}
          className="grid gap-2"
        >
          <h3
            id={`${servingsId}-sides`}
            className="font-medium text-muted-foreground text-sm uppercase tracking-wide"
          >
            Tillbehör
          </h3>
          <ul className="flex flex-wrap gap-1.5">
            {recipe.sides.map((side) => {
              const name = sideName(side, ingredients, recipes)
              const chip =
                'inline-flex items-center gap-1.5 rounded-full border bg-secondary px-3 py-1 text-secondary-foreground text-sm'
              return (
                <li key={sideKey(side)}>
                  {side.kind === 'recipe' && name && onOpenRecipe ? (
                    <button
                      type="button"
                      onClick={() => onOpenRecipe(side.recipeId)}
                      className={`${chip} cursor-pointer outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50`}
                    >
                      <SideIcon className="size-3.5 shrink-0" />
                      {name}
                      <span className="sr-only"> (recept)</span>
                    </button>
                  ) : side.kind === 'recipe' && name ? (
                    <Link
                      to="/recipes/$recipeId"
                      params={{
                        recipeId: side.recipeId
                      }}
                      className={`${chip} outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50`}
                    >
                      <SideIcon className="size-3.5 shrink-0" />
                      {name}
                      <span className="sr-only"> (recept)</span>
                    </Link>
                  ) : (
                    <span className={chip}>
                      <span className={name ? undefined : 'italic'}>
                        {name ??
                          (side.kind === 'recipe'
                            ? 'Okänt recept'
                            : 'Okänd ingrediens')}
                      </span>
                    </span>
                  )}
                </li>
              )
            })}
          </ul>
        </section>
      ) : null}

      {recipe.isSide ? (
        <section
          aria-labelledby={`${servingsId}-mains`}
          className="grid gap-2"
        >
          <h3
            id={`${servingsId}-mains`}
            className="font-medium text-muted-foreground text-sm uppercase tracking-wide"
          >
            Tillbehör till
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
          ) : (
            <p className="text-muted-foreground text-sm">
              Inget recept har det som tillbehör än. Lägg till det under
              Tillbehör på ett huvudrecept.
            </p>
          )}
        </section>
      ) : null}

      {recipe.instructions ? (
        <section className="grid gap-2">
          <h3 className="font-medium text-muted-foreground text-sm uppercase tracking-wide">
            Gör så här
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
          Originalrecept
        </a>
      ) : null}
    </article>
  )
}
