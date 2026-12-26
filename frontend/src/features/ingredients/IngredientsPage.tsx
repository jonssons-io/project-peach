import {
  type Announcements,
  DndContext,
  type DragEndEvent,
  DragOverlay,
  type DragStartEvent,
  KeyboardSensor,
  PointerSensor,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors
} from '@dnd-kit/core'
import { useQuery } from '@tanstack/react-query'
import {
  EllipsisVerticalIcon,
  GripVerticalIcon,
  PencilIcon,
  PlusIcon,
  SearchIcon,
  Trash2Icon
} from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { offlineRemoveMessage, offlineSaveMessage } from '@/api/offline'
import { isConflict } from '@/api/problem'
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
  type UnusedIngredient,
  useUnusedIngredient
} from '@/features/recipes/usage'
import { t } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import {
  type Ingredient,
  ingredientsQueryOptions,
  type ProteinFamily,
  proteinFamiliesQueryOptions,
  type StoreCategory,
  storeCategoriesQueryOptions,
  useDeleteIngredient,
  useMoveIngredient
} from './api'
import { IngredientDetails } from './IngredientDetails'
import { IngredientDrawer } from './IngredientDrawer'
import {
  groupIngredients,
  type IngredientGroup,
  ingredientInUseMessage,
  unitShort
} from './labels'
import { StoreCategoryDrawer } from './StoreCategoryDrawer'

/** The ingredient stays set while the drawer animates closed. */
type DrawerState = {
  open: boolean
  ingredient?: Ingredient
}

/** The household's ingredients, grouped by store category. */
export function IngredientsPage() {
  const { t } = useTranslation()
  const ingredients = useQuery(ingredientsQueryOptions())
  const categories = useQuery(storeCategoriesQueryOptions())
  const families = useQuery(proteinFamiliesQueryOptions())
  const [search, setSearch] = useState('')
  const [drawer, setDrawer] = useState<DrawerState>({
    open: false
  })
  const [renaming, setRenaming] = useState<{
    open: boolean
    category?: StoreCategory
  }>({
    open: false
  })
  const [deleting, setDeleting] = useState<Ingredient>()
  const remove = useDeleteIngredient()

  const openNew = () =>
    setDrawer({
      open: true
    })
  const openEdit = (ingredient: Ingredient) =>
    setDrawer({
      open: true,
      ingredient
    })
  const askDelete = (ingredient: Ingredient) => {
    remove.reset()
    setDeleting(ingredient)
  }

  return (
    <section className="grid gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="font-semibold text-2xl">
          {t('ingredients.page.title')}
        </h1>
        <Button onClick={openNew}>
          <PlusIcon />
          {t('ingredients.page.new')}
        </Button>
      </div>

      {ingredients.isPending || categories.isPending || families.isPending ? (
        <p className="text-muted-foreground">{t('ingredients.page.loading')}</p>
      ) : ingredients.isError || categories.isError || families.isError ? (
        <div
          role="alert"
          className="grid justify-items-start gap-3"
        >
          <p>{t('ingredients.page.loadFailed')}</p>
          <Button
            variant="outline"
            onClick={() => {
              void ingredients.refetch()
              void categories.refetch()
              void families.refetch()
            }}
          >
            {t('common.retry')}
          </Button>
        </div>
      ) : ingredients.data.length === 0 ? (
        <div className="grid justify-items-start gap-3 rounded-lg border border-dashed p-6">
          <p className="font-medium">{t('ingredients.page.emptyTitle')}</p>
          <p className="text-muted-foreground text-sm">
            {t('ingredients.page.emptyDescription')}
          </p>
          <Button onClick={openNew}>
            <PlusIcon />
            {t('ingredients.page.addFirst')}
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
              aria-label={t('ingredients.page.search')}
              placeholder={t('ingredients.page.search')}
              className="pl-9"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </div>
          <IngredientGroups
            groups={groupIngredients(ingredients.data, categories.data, search)}
            families={families.data}
            onEdit={openEdit}
            onDelete={askDelete}
            onRenameCategory={(category) =>
              setRenaming({
                open: true,
                category
              })
            }
          />
        </>
      )}

      <IngredientDrawer
        open={drawer.open}
        ingredient={drawer.ingredient}
        onOpenChange={(open) =>
          setDrawer((current) => ({
            ...current,
            open
          }))
        }
      />

      <StoreCategoryDrawer
        open={renaming.open}
        category={renaming.category}
        onOpenChange={(open) =>
          setRenaming((current) => ({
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
        title={
          deleting
            ? t('ingredients.page.confirmRemove.title', {
                name: deleting.name
              })
            : t('ingredients.page.confirmRemove.titleFallback')
        }
        description={t('ingredients.page.confirmRemove.description')}
        confirmLabel={t('common.remove')}
        pendingLabel={t('ingredients.page.confirmRemove.pending')}
        destructive
        pending={remove.isPending}
        error={
          !remove.isError
            ? undefined
            : isConflict(remove.error)
              ? ingredientInUseMessage(remove.variables.name)
              : (offlineRemoveMessage(remove.error) ??
                t('ingredients.page.confirmRemove.failed'))
        }
        onConfirm={() => {
          if (!deleting) return
          remove.mutate(deleting, {
            onSuccess: () => setDeleting(undefined)
          })
        }}
      />
    </section>
  )
}

type GroupsProps = {
  groups: IngredientGroup[]
  families: ProteinFamily[]
  onEdit: (ingredient: Ingredient) => void
  onDelete: (ingredient: Ingredient) => void
  onRenameCategory: (category: StoreCategory) => void
}

type DropData = {
  category: string
}

type DragData = {
  ingredient: Ingredient
}

function dragName(data: unknown): string {
  return (
    (data as DragData | undefined)?.ingredient.name ??
    t('ingredients.page.drag.ingredientFallback')
  )
}

function dropName(data: unknown): string {
  return (
    (data as DropData | undefined)?.category ??
    t('ingredients.page.drag.categoryFallback')
  )
}

// Read by screen readers while dragging with the keyboard (or a pointer).
const announcements: Announcements = {
  onDragStart: ({ active }) =>
    t('ingredients.page.drag.start', {
      name: dragName(active.data.current)
    }),
  onDragOver: ({ active, over }) =>
    over
      ? t('ingredients.page.drag.over', {
          name: dragName(active.data.current),
          category: dropName(over.data.current)
        })
      : t('ingredients.page.drag.overNothing', {
          name: dragName(active.data.current)
        }),
  onDragEnd: ({ active, over }) =>
    over
      ? t('ingredients.page.drag.dropped', {
          name: dragName(active.data.current),
          category: dropName(over.data.current)
        })
      : t('ingredients.page.drag.droppedOutside', {
          name: dragName(active.data.current)
        }),
  onDragCancel: ({ active }) =>
    t('ingredients.page.drag.cancelled', {
      name: dragName(active.data.current)
    })
}

/**
 * The categories and their ingredients. An ingredient's grip handle drags
 * it to another category, which saves its new store category.
 */
function IngredientGroups({
  groups,
  families,
  onEdit,
  onDelete,
  onRenameCategory
}: GroupsProps) {
  const { t } = useTranslation()
  const move = useMoveIngredient()
  const unusedIngredient = useUnusedIngredient()
  const [dragging, setDragging] = useState<Ingredient>()
  const sensors = useSensors(
    useSensor(PointerSensor, {
      activationConstraint: {
        distance: 4
      }
    }),
    useSensor(KeyboardSensor)
  )

  const handleDragStart = ({ active }: DragStartEvent) => {
    move.reset()
    setDragging((active.data.current as DragData).ingredient)
  }

  const handleDragEnd = ({ active, over }: DragEndEvent) => {
    setDragging(undefined)
    const ingredient = (active.data.current as DragData).ingredient
    const storeCategoryId = over?.id
    if (
      typeof storeCategoryId !== 'string' ||
      storeCategoryId === ingredient.storeCategoryId
    ) {
      return
    }
    move.mutate({
      ingredient,
      storeCategoryId
    })
  }

  if (groups.length === 0) {
    return (
      <p className="text-muted-foreground">{t('ingredients.page.noMatches')}</p>
    )
  }

  return (
    <DndContext
      sensors={sensors}
      accessibility={{
        announcements,
        screenReaderInstructions: {
          draggable: t('ingredients.page.drag.instructions')
        }
      }}
      onDragStart={handleDragStart}
      onDragEnd={handleDragEnd}
      onDragCancel={() => setDragging(undefined)}
    >
      {move.isError ? (
        <p
          role="alert"
          className="text-destructive text-sm"
        >
          {offlineSaveMessage(move.error) ??
            t('ingredients.page.moveFailed', {
              name: move.variables?.ingredient.name ?? ''
            })}
        </p>
      ) : null}
      <div className="grid gap-6">
        {groups.map((group) => (
          <CategoryGroup
            key={group.categoryId ?? 'uncategorised'}
            group={group}
            dragging={dragging}
            onRename={onRenameCategory}
          >
            {group.ingredients.map((ingredient) => (
              <IngredientRow
                key={ingredient.id}
                ingredient={ingredient}
                unused={unusedIngredient(ingredient.id)}
                family={families.find(
                  (f) => f.id === ingredient.proteinFamilyId
                )}
                onEdit={onEdit}
                onDelete={onDelete}
              />
            ))}
          </CategoryGroup>
        ))}
      </div>
      {/* No drop animation: it would fly back to the old category before
          the row appears in the new one. */}
      <DragOverlay dropAnimation={null}>
        {dragging ? (
          <div className="flex items-center gap-3 rounded-lg border bg-background px-3 py-3 shadow-lg">
            <GripVerticalIcon className="size-4 text-muted-foreground" />
            <span className="font-medium">{dragging.name}</span>
          </div>
        ) : null}
      </DragOverlay>
    </DndContext>
  )
}

function CategoryGroup({
  group,
  dragging,
  onRename,
  children
}: {
  group: IngredientGroup
  dragging?: Ingredient
  onRename: (category: StoreCategory) => void
  children: ReactNode
}) {
  const { t } = useTranslation()
  const { setNodeRef, isOver } = useDroppable({
    id: group.categoryId ?? 'uncategorised',
    // Ingredients can't be moved into "Utan kategori".
    disabled: group.categoryId === null,
    data: {
      category: group.category
    } satisfies DropData
  })
  const isTarget =
    dragging !== undefined &&
    group.categoryId !== null &&
    group.categoryId !== dragging.storeCategoryId

  return (
    <section
      aria-label={group.category}
      className="grid gap-2"
    >
      <div className="flex min-h-8 items-center gap-1">
        <h2 className="font-medium text-muted-foreground text-sm uppercase tracking-wide">
          {group.category}
        </h2>
        {/* "Utan kategori" isn't a category, so it has no name to change. */}
        {group.categoryId === null ? null : (
          <Button
            variant="ghost"
            size="icon"
            className="size-8 text-muted-foreground"
            aria-label={t('ingredients.page.renameCategory', {
              name: group.category
            })}
            onClick={() =>
              onRename({
                id: group.categoryId as string,
                name: group.category
              })
            }
          >
            <PencilIcon />
          </Button>
        )}
      </div>
      <div
        ref={setNodeRef}
        className={cn(
          'rounded-lg border transition-colors',
          isTarget && 'border-dashed',
          isTarget && isOver && 'border-primary bg-accent'
        )}
      >
        {group.ingredients.length > 0 ? (
          <ul className="divide-y">{children}</ul>
        ) : (
          <p className="px-4 py-3 text-muted-foreground text-sm">
            {t('ingredients.page.emptyCategory')}
          </p>
        )}
      </div>
    </section>
  )
}

function IngredientRow({
  ingredient,
  unused,
  family,
  onEdit,
  onDelete
}: {
  ingredient: Ingredient
  /** Why the ingredient is never planned; undefined when it can be. */
  unused?: UnusedIngredient
  family?: ProteinFamily
  onEdit: (ingredient: Ingredient) => void
  onDelete: (ingredient: Ingredient) => void
}) {
  const { t } = useTranslation()
  const { setNodeRef, attributes, listeners, isDragging } = useDraggable({
    id: ingredient.id,
    data: {
      ingredient
    } satisfies DragData
  })

  return (
    <li
      ref={setNodeRef}
      className={cn(
        'flex items-center gap-2 py-2 pr-2 pl-1',
        isDragging && 'opacity-40'
      )}
    >
      <button
        type="button"
        {...attributes}
        {...listeners}
        aria-label={t('ingredients.page.move', {
          name: ingredient.name
        })}
        className="flex size-8 shrink-0 cursor-grab touch-none items-center justify-center rounded-md text-muted-foreground outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 active:cursor-grabbing [&_svg]:size-4"
      >
        <GripVerticalIcon />
      </button>
      {/* Phones: name, then the detail chips on a line of their own.
          From sm: one line, with the details pushed right. */}
      <div className="flex min-w-0 flex-1 flex-col gap-1.5 sm:flex-row sm:items-center sm:gap-3">
        <div className="flex min-w-0 items-baseline gap-2">
          <span className="truncate font-medium">{ingredient.name}</span>
          <span className="shrink-0 text-muted-foreground text-sm">
            {unitShort(ingredient.baseUnit)}
          </span>
        </div>
        <IngredientDetails
          ingredient={ingredient}
          unused={unused}
          family={family}
        />
      </div>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button
            variant="ghost"
            size="icon"
            aria-label={t('ingredients.page.moreActions', {
              name: ingredient.name
            })}
          >
            <EllipsisVerticalIcon />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem onSelect={() => onEdit(ingredient)}>
            <PencilIcon />
            {t('common.edit')}
          </DropdownMenuItem>
          <DropdownMenuItem
            onSelect={() => onDelete(ingredient)}
            className="text-destructive focus:text-destructive [&_svg]:text-destructive"
          >
            <Trash2Icon />
            {t('common.remove')}
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    </li>
  )
}
