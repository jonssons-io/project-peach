import { useQuery } from '@tanstack/react-query'
import { Link, useNavigate } from '@tanstack/react-router'
import {
  ClockIcon,
  EllipsisVerticalIcon,
  PencilIcon,
  PlusIcon,
  SearchIcon,
  Trash2Icon,
  UsersIcon
} from 'lucide-react'
import { type ReactNode, useEffect, useState } from 'react'
import { ConfirmDialog } from '@/components/dialog/ConfirmDialog'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger
} from '@/components/ui/dropdown-menu'
import { Input } from '@/components/ui/input'
import {
  ingredientsQueryOptions,
  proteinFamiliesQueryOptions
} from '@/features/ingredients/api'
import { FrozenIcon } from '@/features/ingredients/icons'
import { cn } from '@/lib/utils'
import { type Recipe, recipesQueryOptions, useDeleteRecipe } from './api'
import { recipeDeleteErrorMessage } from './labels'
import { recipeEmoji, recipeProtein } from './protein'
import { LeftoverIcon, RecipeEmoji, SpecialTagChips } from './RecipeDetails'
import { NewRecipePane, RecipePane } from './RecipePane'

const collator = new Intl.Collator('sv')

/** How long the pane takes to slide out, in ms (`duration-300` below). */
const PANE_MS = 300

/** What the pane beside the list shows, picked by the route. */
export type RecipePaneTarget =
  | {
      kind: 'recipe'
      recipeId: string
      editing: boolean
    }
  | {
      kind: 'new'
    }

function samePane(a: RecipePaneTarget | null, b: RecipePaneTarget | null) {
  return JSON.stringify(a) === JSON.stringify(b)
}

/** Recipes whose name contains the search, A–Ö. */
export function filterRecipes(recipes: Recipe[], search: string): Recipe[] {
  const query = search.trim().toLocaleLowerCase('sv')
  return recipes
    .filter((r) => !query || r.name.toLocaleLowerCase('sv').includes(query))
    .sort((a, b) => collator.compare(a.name, b.name))
}

/**
 * The household's recipes, and the open recipe (or a new one) in a pane.
 * From `lg` up the list slides left to make room and the pane sits beside
 * it; on smaller screens the pane slides in over the list, full screen.
 */
export function RecipesPage({ pane }: { pane: RecipePaneTarget | null }) {
  const navigate = useNavigate()
  const recipes = useQuery(recipesQueryOptions())
  const [search, setSearch] = useState('')
  const [deleting, setDeleting] = useState<Recipe>()
  const remove = useDeleteRecipe()

  // Keep showing the last pane while it slides out.
  const [shown, setShown] = useState(pane)
  if (pane && !samePane(pane, shown)) setShown(pane)
  useEffect(() => {
    if (pane) return
    const timer = setTimeout(() => setShown(null), PANE_MS)
    return () => clearTimeout(timer)
  }, [
    pane
  ])
  const open = pane !== null

  const openNew = () =>
    void navigate({
      to: '/recipes/new'
    })
  const openRecipe = (recipeId: string, edit = false) =>
    void navigate({
      to: '/recipes/$recipeId',
      params: {
        recipeId
      },
      search: edit
        ? {
            edit: true
          }
        : {}
    })
  const closePane = () =>
    void navigate({
      to: '/recipes'
    })

  return (
    <section className="grid gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="font-semibold text-2xl">Recept</h1>
        <Button onClick={openNew}>
          <PlusIcon />
          Nytt recept
        </Button>
      </div>

      <div
        className={cn(
          'lg:grid lg:items-start lg:transition-[grid-template-columns,column-gap] lg:duration-300 lg:ease-out',
          open
            ? 'lg:grid-cols-[2fr_3fr] lg:gap-x-6'
            : 'lg:grid-cols-[1fr_0fr] lg:gap-x-0'
        )}
      >
        <div className="grid min-w-0 content-start gap-6">
          {recipes.isPending ? (
            <p className="text-muted-foreground">Laddar recept…</p>
          ) : recipes.isError ? (
            <div
              role="alert"
              className="grid justify-items-start gap-3"
            >
              <p>Det gick inte att hämta recepten.</p>
              <Button
                variant="outline"
                onClick={() => void recipes.refetch()}
              >
                Försök igen
              </Button>
            </div>
          ) : recipes.data.length === 0 ? (
            <div className="grid justify-items-start gap-3 rounded-lg border border-dashed p-6">
              <p className="font-medium">Inga recept än</p>
              <p className="text-muted-foreground text-sm">
                Skriv in rätterna ni brukar laga, så kan de planeras in.
              </p>
              <Button onClick={openNew}>
                <PlusIcon />
                Lägg till det första
              </Button>
            </div>
          ) : (
            <>
              <div className="relative max-w-sm">
                <SearchIcon
                  aria-hidden
                  className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
                />
                <Input
                  type="search"
                  aria-label="Sök recept"
                  placeholder="Sök recept"
                  className="pl-9"
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                />
              </div>
              <RecipeSections
                recipes={filterRecipes(recipes.data, search)}
                compact={open}
                activeId={pane?.kind === 'recipe' ? pane.recipeId : undefined}
                onEdit={(recipe) => openRecipe(recipe.id, true)}
                onDelete={(recipe) => {
                  remove.reset()
                  setDeleting(recipe)
                }}
              />
            </>
          )}
        </div>

        {/* Phones: fixed over the list, sliding in from the right. From lg:
            the second grid column, which grows from nothing; the card keeps
            its width meanwhile, so it's revealed rather than squeezed. */}
        <section
          aria-label="Receptet"
          hidden={shown === null}
          className={cn(
            'fixed inset-0 z-50 transition-transform duration-300 ease-out',
            'lg:sticky lg:top-20 lg:z-auto lg:h-[calc(100dvh-7rem)] lg:min-w-0 lg:translate-x-0 lg:overflow-hidden lg:transition-none',
            open ? 'translate-x-0' : 'translate-x-full'
          )}
        >
          <div className="h-full lg:min-w-[28rem]">
            {shown?.kind === 'recipe' ? (
              <RecipePane
                key={shown.recipeId}
                recipeId={shown.recipeId}
                editing={shown.editing}
                onEdit={() => openRecipe(shown.recipeId, true)}
                onStopEditing={() => openRecipe(shown.recipeId)}
                onClose={closePane}
              />
            ) : shown?.kind === 'new' ? (
              <NewRecipePane
                onClose={closePane}
                onCreated={(recipe) => openRecipe(recipe.id)}
              />
            ) : null}
          </div>
        </section>
      </div>

      <ConfirmDialog
        open={deleting !== undefined}
        onOpenChange={(isOpen) => {
          if (!isOpen) setDeleting(undefined)
        }}
        title={`Ta bort ${deleting?.name ?? 'receptet'}?`}
        description="Receptet tas bort för hela hushållet, och planerade middagar med det från i dag tas bort ur planen. Det går inte att ångra."
        confirmLabel="Ta bort"
        pendingLabel="Tar bort…"
        destructive
        pending={remove.isPending}
        error={
          remove.isError
            ? recipeDeleteErrorMessage(
                remove.error,
                deleting?.name ?? 'receptet'
              )
            : undefined
        }
        onConfirm={() => {
          if (!deleting) return
          remove.mutate(deleting, {
            onSuccess: () => {
              if (pane?.kind === 'recipe' && pane.recipeId === deleting.id) {
                closePane()
              }
              setDeleting(undefined)
            }
          })
        }}
      />
    </section>
  )
}

type RecipeListProps = {
  recipes: Recipe[]
  /** One column even on wide screens: the pane is open beside the list. */
  compact: boolean
  /** The recipe open in the pane, highlighted. */
  activeId?: string
  onEdit: (recipe: Recipe) => void
  onDelete: (recipe: Recipe) => void
}

/**
 * The mains, then the sides (#53), each under its own heading. A section
 * with no recipes (e.g. none match the search) is left out.
 */
function RecipeSections({ recipes, ...props }: RecipeListProps) {
  const mains = recipes.filter((recipe) => !recipe.isSide)
  const sides = recipes.filter((recipe) => recipe.isSide)

  if (recipes.length === 0) {
    return (
      <p className="text-muted-foreground">Inga recept matchar sökningen.</p>
    )
  }

  return (
    <div className="grid gap-8">
      {[
        {
          title: 'Huvudrätter',
          list: mains
        },
        {
          title: 'Tillbehör',
          list: sides
        }
      ]
        .filter((section) => section.list.length > 0)
        .map((section) => (
          <section
            key={section.title}
            aria-label={section.title}
            className="grid gap-2"
          >
            <h2 className="font-medium text-muted-foreground text-sm uppercase tracking-wide">
              {section.title}
            </h2>
            <RecipeList
              recipes={section.list}
              {...props}
            />
          </section>
        ))}
    </div>
  )
}

/**
 * The recipes as light rows, in two columns from `sm` up (one when
 * `compact`). Each row: the recipe's emoji, the name, and one line of
 * facts under it (time, servings, the main protein, then the leftover and
 * freezer icons, so rows line up). Every item in the facts line is as tall
 * as the line, with its icon centred.
 */
function RecipeList({
  recipes,
  compact,
  activeId,
  onEdit,
  onDelete
}: RecipeListProps) {
  // Only for the protein families: the list shows without them.
  const ingredients = useQuery(ingredientsQueryOptions())
  const families = useQuery(proteinFamiliesQueryOptions())

  return (
    <ul
      className={cn('grid gap-x-6 sm:grid-cols-2', compact && 'lg:grid-cols-1')}
    >
      {recipes.map((recipe) => {
        const protein = recipeProtein(
          recipe,
          ingredients.data ?? [],
          families.data ?? []
        )
        const active = recipe.id === activeId
        return (
          <li
            key={recipe.id}
            className={cn(
              'flex items-stretch gap-1 rounded-md border-b',
              active && 'bg-accent'
            )}
          >
            <Link
              to="/recipes/$recipeId"
              params={{
                recipeId: recipe.id
              }}
              aria-current={active ? 'true' : undefined}
              className="flex min-w-0 flex-1 items-stretch gap-3 rounded-md py-3 pr-2 pl-1 outline-none hover:bg-accent/50 focus-visible:ring-[3px] focus-visible:ring-ring/50"
            >
              <RecipeEmoji emoji={recipeEmoji(recipe.emoji, protein)} />
              <span className="grid min-w-0 flex-1 content-center gap-0.5">
                <span className="flex min-w-0 items-center gap-2">
                  <span className="truncate font-medium">{recipe.name}</span>
                  <SpecialTagChips tags={recipe.specialTags} />
                </span>
                <span className="flex min-w-0 items-stretch gap-3 text-muted-foreground text-sm">
                  <Fact
                    icon={<ClockIcon />}
                    label={`${recipe.cookingMinutes} minuter`}
                  >
                    {recipe.cookingMinutes} min
                  </Fact>
                  <Fact
                    icon={<UsersIcon />}
                    label={`${recipe.servings} portioner`}
                  >
                    {recipe.servings}
                  </Fact>
                  {protein ? (
                    <span className="flex min-w-0 items-center">
                      <span className="truncate">
                        <span className="sr-only">Protein: </span>
                        {protein.ingredient.name}
                      </span>
                    </span>
                  ) : null}
                  {recipe.leftoverFriendly ? (
                    <Fact
                      icon={<LeftoverIcon />}
                      label="Restvänlig"
                    />
                  ) : null}
                  {recipe.freezable ? (
                    <Fact
                      icon={<FrozenIcon />}
                      label="Går att frysa"
                    />
                  ) : null}
                </span>
              </span>
            </Link>
            <span className="flex items-center">
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Fler val för ${recipe.name}`}
                  >
                    <EllipsisVerticalIcon />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                  <DropdownMenuItem onSelect={() => onEdit(recipe)}>
                    <PencilIcon />
                    Redigera
                  </DropdownMenuItem>
                  <DropdownMenuItem
                    onSelect={() => onDelete(recipe)}
                    className="text-destructive focus:text-destructive [&_svg]:text-destructive"
                  >
                    <Trash2Icon />
                    Ta bort
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </span>
          </li>
        )
      })}
    </ul>
  )
}

/**
 * One fact in a row: an icon, with optional short text. `label` is the
 * hover text and what screen readers hear in place of the short text.
 */
function Fact({
  icon,
  label,
  children
}: {
  icon: ReactNode
  label: string
  children?: ReactNode
}) {
  return (
    <span
      title={label}
      className="flex shrink-0 items-center gap-1 tabular-nums [&_svg]:size-3.5 [&_svg]:shrink-0"
    >
      <span
        aria-hidden
        className="flex items-center"
      >
        {icon}
      </span>
      {children ? <span aria-hidden>{children}</span> : null}
      <span className="sr-only">{label}</span>
    </span>
  )
}
