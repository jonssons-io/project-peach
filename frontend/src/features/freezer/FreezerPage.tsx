import { useQuery } from '@tanstack/react-query'
import { PencilIcon, PlusIcon, Trash2Icon } from 'lucide-react'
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
import {
  type FreezerPack,
  freezerStashQueryOptions,
  useDeleteFreezerPack
} from './api'
import {
  chipLabel,
  formatSize,
  groupStash,
  isLoose,
  type StashGroup,
  sizeChips
} from './labels'
import { PackDrawer } from './PackDrawer'

/** The pack and ingredient stay set while the drawer animates closed. */
type DrawerState = {
  open: boolean
  pack?: FreezerPack
  ingredientId?: string
}

/** The Freezer Stash: every pack in the freezer, grouped per ingredient. */
export function FreezerPage() {
  const stash = useQuery(freezerStashQueryOptions())
  const ingredients = useQuery(ingredientsQueryOptions())
  const [drawer, setDrawer] = useState<DrawerState>({
    open: false
  })
  const [deleting, setDeleting] = useState<{
    pack: FreezerPack
    label: string
  }>()
  const remove = useDeleteFreezerPack()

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
    remove.reset()
    setDeleting({
      pack,
      label
    })
  }

  const groups =
    stash.data && ingredients.data
      ? groupStash(stash.data, ingredients.data)
      : []

  return (
    <section className="grid gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="flex items-center gap-2 font-semibold text-2xl">
          <FrozenIcon className="size-6" />
          Frysen
        </h1>
        <Button onClick={() => openNew()}>
          <PlusIcon />
          Lägg i frysen
        </Button>
      </div>

      {stash.isPending || ingredients.isPending ? (
        <p className="text-muted-foreground">Laddar frysen…</p>
      ) : stash.isError || ingredients.isError ? (
        <div
          role="alert"
          className="grid justify-items-start gap-3"
        >
          <p>Det gick inte att hämta frysen.</p>
          <Button
            variant="outline"
            onClick={() => {
              void stash.refetch()
              void ingredients.refetch()
            }}
          >
            Försök igen
          </Button>
        </div>
      ) : groups.length === 0 ? (
        <div className="grid justify-items-start gap-3 rounded-lg border border-dashed p-6">
          <p className="font-medium">Frysen är tom</p>
          <p className="text-muted-foreground text-sm">
            Lägg in det ni har i frysen, en förpackning i taget eller flera lika
            stora på en gång. Planeringen använder det som finns här.
          </p>
          <Button onClick={() => openNew()}>
            <PlusIcon />
            Lägg i frysen
          </Button>
        </div>
      ) : (
        <div className="grid gap-6">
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

      <ConfirmDialog
        open={deleting !== undefined}
        onOpenChange={(open) => {
          if (!open) setDeleting(undefined)
        }}
        title={`Ta bort ${deleting?.label ?? 'förpackningen'}?`}
        description="Förpackningen tas bort från frysen. Det går inte att ångra."
        confirmLabel="Ta bort"
        pendingLabel="Tar bort…"
        destructive
        pending={remove.isPending}
        error={
          remove.isError
            ? 'Det gick inte att ta bort förpackningen. Försök igen.'
            : undefined
        }
        onConfirm={() => {
          if (!deleting) return
          remove.mutate(deleting.pack, {
            onSuccess: () => setDeleting(undefined)
          })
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
      <h2 className="flex items-center gap-1.5 font-medium text-muted-foreground text-sm">
        <FrozenIcon className="size-4" />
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
