import { useQuery } from '@tanstack/react-query'
import { Link, useNavigate } from '@tanstack/react-router'
import {
  ClockIcon,
  EllipsisVerticalIcon,
  HeartIcon,
  LinkIcon,
  PencilIcon,
  PlusIcon,
  SearchIcon,
  Trash2Icon,
  TriangleAlertIcon,
  UsersIcon
} from 'lucide-react'
import { type ReactNode, useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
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
import {
  type Recipe,
  type RecipeDraft,
  recipesQueryOptions,
  useDeleteRecipe
} from './api'
import { ImportDrawer } from './ImportDrawer'
import { cookingTime, recipeDeleteErrorMessage } from './labels'
import { recipeEmoji, recipeProtein } from './protein'
import {
  FavouriteIcon,
  LeftoverIcon,
  RecipeEmoji,
  SpecialTagChips
} from './RecipeDetails'
import { NewRecipePane, RecipePane } from './RecipePane'
import { unusedSides } from './usage'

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

/** Recipes whose name contains the search, or only its favourites, A–Ö. */
export function filterRecipes(
  recipes: Recipe[],
  search: string,
  favouritesOnly = false
): Recipe[] {
  const query = search.trim().toLocaleLowerCase('sv')
  return recipes
    .filter((r) => !favouritesOnly || r.favourite)
    .filter((r) => !query || r.name.toLocaleLowerCase('sv').includes(query))
    .sort((a, b) => collator.compare(a.name, b.name))
}

/**
 * The household's recipes, and the open recipe (or a new one) in a pane.
 * From `lg` up the list slides left to make room and the pane sits beside
 * it; on smaller screens the pane slides in over the list, full screen.
 */
export function RecipesPage({ pane }: { pane: RecipePaneTarget | null }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const recipes = useQuery(recipesQueryOptions())
  const [search, setSearch] = useState('')
  const [favouritesOnly, setFavouritesOnly] = useState(false)
  const [deleting, setDeleting] = useState<Recipe>()
  // "Import from link" (#249): its drawer, and the draft it read, which the
  // new-recipe pane then shows for review. A second import
  // starts a fresh form (the pane is keyed by `id`).
  const [importing, setImporting] = useState(false)
  const [imported, setImported] = useState<{
    id: number
    draft: RecipeDraft
  }>()
  const remove = useDeleteRecipe()

  // Keep showing the last pane while it slides out.
  const [shown, setShown] = useState(pane)
  if (pane && !samePane(pane, shown)) setShown(pane)
  useEffect(() => {
    if (pane) return
    const timer = setTimeout(() => {
      setShown(null)
      // A closed pane forgets its draft, so a later new recipe starts empty.
      setImported(undefined)
    }, PANE_MS)
    return () => clearTimeout(timer)
  }, [
    pane
  ])
  const open = pane !== null

  // On smaller screens the pane covers the list, so the list behind it
  // mustn't scroll, or show a scrollbar beside the pane.
  useEffect(() => {
    if (!open) return
    const page = document.documentElement
    page.classList.add('max-lg:overflow-hidden')
    return () => page.classList.remove('max-lg:overflow-hidden')
  }, [
    open
  ])

  const openNew = () => {
    setImported(undefined)
    void navigate({
      to: '/recipes/new'
    })
  }
  const reviewDraft = (draft: RecipeDraft) => {
    setImported((current) => ({
      id: (current?.id ?? 0) + 1,
      draft
    }))
    setImporting(false)
    void navigate({
      to: '/recipes/new'
    })
  }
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
        <h1 className="font-semibold text-2xl">{t('recipes.page.title')}</h1>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            onClick={() => setImporting(true)}
          >
            <LinkIcon />
            {t('recipes.page.importFromLink')}
          </Button>
          <Button onClick={openNew}>
            <PlusIcon />
            {t('recipes.page.newRecipe')}
          </Button>
        </div>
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
            <p className="text-muted-foreground">{t('recipes.page.loading')}</p>
          ) : recipes.isError ? (
            <div
              role="alert"
              className="grid justify-items-start gap-3"
            >
              <p>{t('recipes.page.loadFailed')}</p>
              <Button
                variant="outline"
                onClick={() => void recipes.refetch()}
              >
                {t('common.retry')}
              </Button>
            </div>
          ) : recipes.data.length === 0 ? (
            <div className="grid justify-items-start gap-3 rounded-lg border border-dashed p-6">
              <p className="font-medium">{t('recipes.page.emptyTitle')}</p>
              <p className="text-muted-foreground text-sm">
                {t('recipes.page.emptyText')}
              </p>
              <Button onClick={openNew}>
                <PlusIcon />
                {t('recipes.page.addFirst')}
              </Button>
            </div>
          ) : (
            <>
              <div className="flex max-w-lg flex-wrap items-center gap-2">
                <div className="relative min-w-48 max-w-sm flex-1">
                  <SearchIcon
                    aria-hidden
                    className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
                  />
                  <Input
                    type="search"
                    aria-label={t('recipes.page.search')}
                    placeholder={t('recipes.page.search')}
                    className="pl-9"
                    value={search}
                    onChange={(event) => setSearch(event.target.value)}
                  />
                </div>
                <Button
                  variant="outline"
                  aria-pressed={favouritesOnly}
                  className={cn(
                    favouritesOnly &&
                      'border-rose-500/60 bg-rose-500/15 hover:bg-rose-500/20'
                  )}
                  onClick={() => setFavouritesOnly((on) => !on)}
                >
                  {favouritesOnly ? <FavouriteIcon /> : <HeartIcon />}
                  {t('recipes.page.favourites')}
                </Button>
              </div>
              <RecipeSections
                recipes={filterRecipes(recipes.data, search, favouritesOnly)}
                unused={unusedSides(recipes.data)}
                emptyText={
                  favouritesOnly
                    ? t('recipes.page.noFavourites')
                    : t('recipes.page.noMatches')
                }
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
          aria-label={t('recipes.page.paneLabel')}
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
                key={imported?.id ?? 0}
                draft={imported?.draft}
                onClose={closePane}
                onCreated={(recipe) => openRecipe(recipe.id)}
              />
            ) : null}
          </div>
        </section>
      </div>

      <ImportDrawer
        open={importing}
        onOpenChange={setImporting}
        onDraft={reviewDraft}
      />

      <ConfirmDialog
        open={deleting !== undefined}
        onOpenChange={(isOpen) => {
          if (!isOpen) setDeleting(undefined)
        }}
        title={
          deleting
            ? t('recipes.deleteDialog.title', {
                name: deleting.name
              })
            : t('recipes.deleteDialog.titleUnnamed')
        }
        description={t('recipes.deleteDialog.description')}
        confirmLabel={t('common.remove')}
        pendingLabel={t('recipes.deleteDialog.pending')}
        destructive
        pending={remove.isPending}
        error={
          remove.isError
            ? recipeDeleteErrorMessage(
                remove.error,
                deleting?.name ?? t('recipes.deleteDialog.fallbackName')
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
  /** The sides no main has, which get a warning (#384). */
  unused: Recipe[]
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
function RecipeSections({
  recipes,
  emptyText,
  ...props
}: RecipeListProps & {
  /** Shown when no recipe passes the filters. */
  emptyText: string
}) {
  const { t } = useTranslation()
  const mains = recipes.filter((recipe) => !recipe.isSide)
  const sides = recipes.filter((recipe) => recipe.isSide)

  if (recipes.length === 0) {
    return <p className="text-muted-foreground">{emptyText}</p>
  }

  return (
    <div className="grid gap-8">
      {[
        {
          kind: 'mains',
          title: t('recipes.page.mains'),
          list: mains
        },
        {
          kind: 'sides',
          title: t('recipes.page.sides'),
          list: sides
        }
      ]
        .filter((section) => section.list.length > 0)
        .map((section) => (
          <section
            key={section.kind}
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
 * facts under it (a warning on an unused side, time, servings, the main protein, then the heart, leftover
 * and freezer icons, so rows line up). Every item in the facts line is as tall
 * as the line, with its icon centred.
 */
function RecipeList({
  recipes,
  unused,
  compact,
  activeId,
  onEdit,
  onDelete
}: RecipeListProps) {
  const { t } = useTranslation()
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
        const isUnused = unused.includes(recipe)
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
                <span
                  className={cn(
                    'flex min-w-0 items-stretch gap-x-3 text-muted-foreground text-sm',
                    // The warning is long: let the other facts wrap on a phone.
                    isUnused && 'flex-wrap'
                  )}
                >
                  {isUnused ? (
                    <span className="flex shrink-0 text-amber-700 dark:text-amber-300">
                      <Fact
                        icon={<TriangleAlertIcon />}
                        label={t('recipes.unused.side')}
                      >
                        {t('recipes.unused.sideShort')}
                      </Fact>
                    </span>
                  ) : null}
                  <Fact
                    icon={<ClockIcon />}
                    label={
                      recipe.cookingMinutes === 0
                        ? cookingTime(0)
                        : t('recipes.list.minutesLong', {
                            minutes: recipe.cookingMinutes
                          })
                    }
                  >
                    {cookingTime(recipe.cookingMinutes)}
                  </Fact>
                  <Fact
                    icon={<UsersIcon />}
                    label={t('recipes.list.servingsLong', {
                      servings: recipe.servings
                    })}
                  >
                    {recipe.servings}
                  </Fact>
                  {protein ? (
                    <span className="flex min-w-0 items-center">
                      <span className="truncate">
                        <span className="sr-only">
                          {t('recipes.proteinPrefix')}
                        </span>
                        {protein.ingredient.name}
                      </span>
                    </span>
                  ) : null}
                  {recipe.favourite ? (
                    <Fact
                      icon={<FavouriteIcon />}
                      label={t('recipes.tags.favourite')}
                    />
                  ) : null}
                  {recipe.leftoverFriendly ? (
                    <Fact
                      icon={<LeftoverIcon />}
                      label={t('recipes.tags.leftoverFriendly')}
                    />
                  ) : null}
                  {recipe.freezable ? (
                    <Fact
                      icon={<FrozenIcon />}
                      label={t('recipes.tags.freezable')}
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
                    aria-label={t('recipes.list.moreActions', {
                      name: recipe.name
                    })}
                  >
                    <EllipsisVerticalIcon />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                  <DropdownMenuItem onSelect={() => onEdit(recipe)}>
                    <PencilIcon />
                    {t('common.edit')}
                  </DropdownMenuItem>
                  <DropdownMenuItem
                    onSelect={() => onDelete(recipe)}
                    className="text-destructive focus:text-destructive [&_svg]:text-destructive"
                  >
                    <Trash2Icon />
                    {t('common.remove')}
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
