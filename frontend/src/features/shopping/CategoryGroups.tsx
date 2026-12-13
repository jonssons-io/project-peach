import {
  type CollisionDetection,
  closestCenter,
  DndContext,
  type DragEndEvent,
  type DragOverEvent,
  DragOverlay,
  type DragStartEvent,
  PointerSensor,
  pointerWithin,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors
} from '@dnd-kit/core'
import { ArrowDownIcon, ArrowUpIcon, GripVerticalIcon } from 'lucide-react'
import { type ReactNode, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

export type CategoryGroup = {
  /** Null for the items with no (known) category, which stay last. */
  categoryId: string | null
  title: string
  children: ReactNode
}

type Props = {
  groups: CategoryGroup[]
  /**
   * Moves a category to where another is (#170): down puts it after the
   * target, up before it. Leave out for a list whose order can't change
   * (Lista).
   */
  onMove?: (id: string, targetId: string) => void
}

type Direction = 'up' | 'down'

// The pointer's section, or the nearest one when it's between them (the
// gap between sections, or past the last one in a column).
const collision: CollisionDetection = (args) => {
  const within = pointerWithin(args)
  return within.length > 0 ? within : closestCenter(args)
}

/**
 * The store categories of a shopping list, each a heading with its rows.
 * With `onMove`, each heading has buttons to move it up or down, and from
 * the sm breakpoint a handle to drag it by.
 */
export function CategoryGroups({ groups, onMove }: Props) {
  const { t } = useTranslation()
  const [dragging, setDragging] = useState<string | null>(null)
  const [over, setOver] = useState<string | null>(null)
  const [announcement, setAnnouncement] = useState('')
  const [refocus, setRefocus] = useState<{
    id: string
    direction: Direction
  } | null>(null)
  const container = useRef<HTMLDivElement>(null)
  const sensors = useSensors(
    useSensor(PointerSensor, {
      activationConstraint: {
        distance: 4
      }
    })
  )

  const movable = groups.filter(
    (
      group
    ): group is CategoryGroup & {
      categoryId: string
    } => group.categoryId !== null
  )
  const index = (id: string | null) =>
    movable.findIndex((group) => group.categoryId === id)
  const title = (id: string | null) =>
    movable.find((group) => group.categoryId === id)?.title ?? ''

  // A section moved by its buttons is put back in the page, which drops the
  // focus: give it back to the same button, or the other one at an end.
  const order = movable.map((group) => group.categoryId).join()
  // biome-ignore lint/correctness/useExhaustiveDependencies: runs when the order changes
  useEffect(() => {
    if (!refocus) return
    const find = (direction: Direction) =>
      container.current?.querySelector<HTMLButtonElement>(
        `[data-move="${refocus.id}:${direction}"]`
      )
    const same = find(refocus.direction)
    const other = find(refocus.direction === 'up' ? 'down' : 'up')
    ;(same && !same.disabled ? same : other)?.focus()
    setRefocus(null)
  }, [
    order
  ])

  const moveBy = (id: string, direction: Direction) => {
    const target = movable[index(id) + (direction === 'up' ? -1 : 1)]
    if (!target || !onMove) return
    onMove(id, target.categoryId)
    setRefocus({
      id,
      direction
    })
    setAnnouncement(
      direction === 'up'
        ? t('shopping.categories.movedUp', {
            name: title(id)
          })
        : t('shopping.categories.movedDown', {
            name: title(id)
          })
    )
  }

  const handleDragStart = ({ active }: DragStartEvent) =>
    setDragging(String(active.id))
  const handleDragOver = ({ over }: DragOverEvent) =>
    setOver(over ? String(over.id) : null)
  const handleDragEnd = ({ active, over }: DragEndEvent) => {
    setDragging(null)
    setOver(null)
    const id = String(active.id)
    if (!over || over.id === id || index(String(over.id)) === -1) return
    onMove?.(id, String(over.id))
  }
  const handleDragCancel = () => {
    setDragging(null)
    setOver(null)
  }

  /** Where the dragged section would land, next to `id`. */
  const dropSide = (id: string): Direction | null => {
    if (!dragging || over !== id || dragging === id) return null
    return index(dragging) > index(id) ? 'up' : 'down'
  }

  const sections = (
    <div
      ref={container}
      className="gap-x-6 sm:columns-2"
    >
      {groups.map((group) =>
        group.categoryId === null || !onMove ? (
          <Section
            key={group.categoryId ?? 'none'}
            title={group.title}
          >
            {group.children}
          </Section>
        ) : (
          <MovableSection
            key={group.categoryId}
            id={group.categoryId}
            title={group.title}
            first={index(group.categoryId) === 0}
            last={index(group.categoryId) === movable.length - 1}
            dragging={dragging === group.categoryId}
            dropSide={dropSide(group.categoryId)}
            onMove={(direction) =>
              moveBy(group.categoryId as string, direction)
            }
          >
            {group.children}
          </MovableSection>
        )
      )}
    </div>
  )

  if (!onMove) return sections

  return (
    <DndContext
      sensors={sensors}
      collisionDetection={collision}
      onDragStart={handleDragStart}
      onDragOver={handleDragOver}
      onDragEnd={handleDragEnd}
      onDragCancel={handleDragCancel}
    >
      {sections}
      <DragOverlay dropAnimation={null}>
        {dragging ? (
          <div className="flex w-max items-center gap-2 rounded-lg border bg-background px-3 py-2 font-medium text-muted-foreground text-sm uppercase tracking-wide shadow-lg">
            <GripVerticalIcon className="size-4" />
            {title(dragging)}
          </div>
        ) : null}
      </DragOverlay>
      <p
        aria-live="polite"
        className="sr-only"
      >
        {announcement}
      </p>
    </DndContext>
  )
}

function Heading({ children }: { children: ReactNode }) {
  return (
    <h3 className="font-medium text-muted-foreground text-sm uppercase tracking-wide">
      {children}
    </h3>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section
      aria-label={title}
      className="mb-6 grid break-inside-avoid gap-2"
    >
      <Heading>{title}</Heading>
      <ul className="divide-y rounded-lg border">{children}</ul>
    </section>
  )
}

function MovableSection({
  id,
  title,
  first,
  last,
  dragging,
  dropSide,
  onMove,
  children
}: {
  id: string
  title: string
  first: boolean
  last: boolean
  dragging: boolean
  /** Shows where a dragged section would land: above or below this one. */
  dropSide: Direction | null
  onMove: (direction: Direction) => void
  children: ReactNode
}) {
  const { t } = useTranslation()
  const drag = useDraggable({
    id
  })
  const drop = useDroppable({
    id
  })

  return (
    <section
      ref={drop.setNodeRef}
      aria-label={title}
      className={cn(
        'relative mb-6 grid break-inside-avoid gap-2',
        dragging && 'opacity-40'
      )}
    >
      {dropSide ? (
        <span
          aria-hidden
          className={cn(
            'absolute inset-x-0 h-1 rounded-full bg-primary',
            dropSide === 'up' ? '-top-3.5' : '-bottom-3.5'
          )}
        />
      ) : null}
      <div className="-my-1 flex items-center gap-1">
        {/* The buttons below do the same for keyboards and screen readers,
            so the handle is for pointers only. Phones use the buttons: the
            handle is hidden there (decided in the #170 review). */}
        <span
          ref={drag.setNodeRef}
          {...drag.listeners}
          aria-hidden
          title={t('shopping.categories.dragHandle')}
          className="-ml-1.5 hidden size-8 shrink-0 cursor-grab touch-none items-center justify-center rounded-md text-muted-foreground hover:bg-accent active:cursor-grabbing sm:flex [&_svg]:size-4"
        >
          <GripVerticalIcon />
        </span>
        <div className="flex-1">
          <Heading>{title}</Heading>
        </div>
        <Button
          variant="ghost"
          size="icon"
          className="size-8 text-muted-foreground"
          data-move={`${id}:up`}
          aria-label={t('shopping.categories.moveUp', {
            name: title
          })}
          disabled={first}
          onClick={() => onMove('up')}
        >
          <ArrowUpIcon />
        </Button>
        <Button
          variant="ghost"
          size="icon"
          className="size-8 text-muted-foreground"
          data-move={`${id}:down`}
          aria-label={t('shopping.categories.moveDown', {
            name: title
          })}
          disabled={last}
          onClick={() => onMove('down')}
        >
          <ArrowDownIcon />
        </Button>
      </div>
      <ul className="divide-y rounded-lg border">{children}</ul>
    </section>
  )
}
