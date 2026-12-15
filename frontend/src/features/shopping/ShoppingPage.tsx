import { useUser } from '@clerk/react'
import { useForm } from '@tanstack/react-form'
import { onlineManager, useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import {
  ArrowRightIcon,
  CheckIcon,
  ClipboardCheckIcon,
  ClockIcon,
  CloudOffIcon,
  HistoryIcon,
  HouseIcon,
  ListChecksIcon,
  PackageOpenIcon,
  PlusIcon,
  ReceiptTextIcon,
  RefreshCwIcon,
  ShoppingCartIcon,
  Trash2Icon,
  UsersIcon
} from 'lucide-react'
import { type ReactNode, useState, useSyncExternalStore } from 'react'
import { useTranslation } from 'react-i18next'
import { ConfirmDialog } from '@/components/dialog/ConfirmDialog'
import { NumberField } from '@/components/form/NumberField'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger
} from '@/components/ui/dropdown-menu'
import {
  type StoreCategory,
  storeCategoriesQueryOptions
} from '@/features/ingredients/api'
import { unitShort } from '@/features/ingredients/labels'
import { readOfflineSession } from '@/features/offline/offline-session'
import { formatPeriod, today } from '@/features/plan/dates'
import { t } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import {
  dismissDroppedChanges,
  droppedChangesCount,
  finishWasDropped,
  isExtraItem,
  LIVE_REFRESH_MS,
  OFFLINE_MAX_AGE_MS,
  type Shopper,
  type ShoppingItem,
  type ShoppingItemStatus,
  type ShoppingList,
  shoppingListsQueryOptions,
  subscribeDroppedChanges,
  useFinishShop,
  usePendingOps,
  useShoppingOp,
  withPendingOps
} from './api'
import { CategoryGroups } from './CategoryGroups'
import { ExtraItemDrawer } from './ExtraItemDrawer'
import {
  defaultList,
  formatAmount,
  formatNames,
  formatShoppingDay,
  groupItems,
  type InventoryRow,
  inventoryRows,
  listState,
  listTitle,
  othersShopping,
  shareAtHome,
  shortListTitle
} from './labels'
import { amountToBuy } from './ops'
import { useStoreOrder } from './store-order'
import { useLiveShopping } from './useLiveShopping'

function useOnline() {
  return useSyncExternalStore(
    (onChange) => onlineManager.subscribe(onChange),
    () => onlineManager.isOnline()
  )
}

/**
 * List: one list at a time, what's left to buy, nothing to tick (#168).
 * Shopping: one list at a time, a check puts an item in the basket.
 * Inventory: every list at once, a check marks it at home.
 */
type Mode = 'list' | 'shop' | 'inventory'

/**
 * The signed-in member's id, also when the app started offline (#106) and
 * Clerk hasn't loaded.
 */
function useMemberId(): string | undefined {
  const { user } = useUser()
  return user?.id ?? readOfflineSession()?.userId
}

type ShoppingPageProps = {
  /** The list picked in the URL, if any. */
  listId?: string
  onSelectList: (listId: string) => void
  /**
   * Set when the app started offline (#106): tries to connect again, for a
   * weak signal the phone doesn't notice.
   */
  onRetry?: () => void
}

/**
 * The active plan's shopping lists, one per shopping day. Before leaving,
 * take inventory of every list at once: mark what's at home, all of it or
 * a part, and confirm. In the store, check items into the basket, leave
 * some for next time, and finish the shop. Works offline: the lists and
 * unsent changes are kept on the phone.
 */
export function ShoppingPage({
  listId,
  onSelectList,
  onRetry
}: ShoppingPageProps) {
  const { t } = useTranslation()
  // The push connection; the 10 s polling rests while it is live (#238).
  const live = useLiveShopping()
  const lists = useQuery({
    ...shoppingListsQueryOptions(),
    refetchInterval: live ? false : LIVE_REFRESH_MS
  })
  const categories = useQuery({
    ...storeCategoriesQueryOptions(),
    // Kept with the lists for offline use.
    gcTime: OFFLINE_MAX_AGE_MS
  })
  // The household's store order (#170), with a new order shown at once.
  const order = useStoreOrder(categories.data ?? [])
  const pending = usePendingOps()
  const online = useOnline()
  const me = useMemberId()
  // The page opens in Lista (#168).
  const [mode, setMode] = useState<Mode>('list')
  const [managingUsual, setManagingUsual] = useState(false)
  // Changes the server turned down, such as ticks on a list that was re-dated.
  const dropped = useSyncExternalStore(
    subscribeDroppedChanges,
    droppedChangesCount
  )
  // A dropped Handla klart is told apart: it's the one that loses a shop.
  const finishDropped = useSyncExternalStore(
    subscribeDroppedChanges,
    finishWasDropped
  )

  const shown = lists.data ? withPendingOps(lists.data, pending) : []
  // Any day can be opened, empty ones too, to add extra items to it.
  const selected =
    shown.find((list) => list.id === listId) ?? defaultList(shown, today())

  return (
    <section className="grid gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="flex items-center gap-2 font-semibold text-2xl">
          <ShoppingCartIcon className="size-6" />
          {t('shopping.page.title')}
        </h1>
        <div className="flex flex-wrap items-center gap-3">
          {/* Usual items need no list, so this works before there is a plan
              (#243). */}
          <Button
            variant="outline"
            onClick={() => setManagingUsual(true)}
          >
            <ListChecksIcon />
            {t('shopping.list.usualItems')}
          </Button>
          {shown.length > 0 ? (
            <ModeSwitch
              mode={mode}
              onChange={setMode}
            />
          ) : null}
        </div>
      </div>

      <ExtraItemDrawer
        open={managingUsual}
        onOpenChange={setManagingUsual}
        categories={order.categories}
      />

      {dropped > 0 ? (
        <p
          role="status"
          className="flex items-start gap-2 rounded-lg bg-muted px-4 py-3 text-sm"
        >
          <span className="flex-1">
            {finishDropped
              ? t('shopping.page.finishDropped')
              : t('shopping.page.changesDropped')}
          </span>
          <Button
            size="sm"
            variant="outline"
            className="-my-1 shrink-0"
            onClick={dismissDroppedChanges}
          >
            {t('common.close')}
          </Button>
        </p>
      ) : null}

      {!online ? (
        <p
          role="status"
          className="flex items-start gap-2 rounded-lg bg-muted px-4 py-3 text-sm"
        >
          <CloudOffIcon className="mt-0.5 size-4 shrink-0" />
          <span className="flex-1">
            {pending.length > 0
              ? t('shopping.page.offlinePending', {
                  count: pending.length
                })
              : t('shopping.page.offline')}
          </span>
          {onRetry ? (
            <Button
              size="sm"
              variant="outline"
              className="-my-1 shrink-0"
              onClick={onRetry}
            >
              <RefreshCwIcon />
              {t('common.retry')}
            </Button>
          ) : null}
        </p>
      ) : null}

      {order.failed ? (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-lg bg-destructive/10 px-4 py-3 text-destructive text-sm"
        >
          <span className="flex-1">{t('shopping.page.orderFailed')}</span>
          <Button
            size="sm"
            variant="outline"
            className="-my-1 shrink-0"
            onClick={order.dismissError}
          >
            {t('shopping.page.ok')}
          </Button>
        </div>
      ) : null}

      {categories.isError && !categories.data && !lists.isError ? (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-lg bg-destructive/10 px-4 py-3 text-destructive text-sm"
        >
          <span className="flex-1">{t('shopping.page.categoriesFailed')}</span>
          <Button
            size="sm"
            variant="outline"
            className="-my-1 shrink-0"
            onClick={() => void categories.refetch()}
          >
            {t('common.retry')}
          </Button>
        </div>
      ) : null}

      {lists.isPending ? (
        <p className="text-muted-foreground">{t('shopping.page.loading')}</p>
      ) : lists.isError && !lists.data ? (
        <div
          role="alert"
          className="grid justify-items-start gap-3"
        >
          <p>{t('shopping.page.loadFailed')}</p>
          <Button
            variant="outline"
            onClick={() => void lists.refetch()}
          >
            {t('common.retry')}
          </Button>
        </div>
      ) : !selected ? (
        <div className="grid justify-items-start gap-3 rounded-lg border border-dashed p-6">
          <p className="font-medium">{t('shopping.page.noLists')}</p>
          <p className="text-muted-foreground text-sm">
            {t('shopping.page.noListsDescription')}
          </p>
          <Link
            to="/"
            className="font-medium text-sm underline underline-offset-4"
          >
            {t('shopping.page.toPlanning')}
          </Link>
        </div>
      ) : mode === 'inventory' ? (
        <InventoryView
          lists={shown}
          categories={order.categories}
          onMoveCategory={order.move}
          onDone={() => setMode('list')}
        />
      ) : (
        <>
          <DayCards
            lists={shown}
            selectedId={selected.id}
            onSelect={onSelectList}
          />
          <ListView
            key={selected.id}
            mode={mode}
            me={me}
            onFinished={() => setMode('list')}
            list={selected}
            otherLists={shown.filter((list) => list.id !== selected.id)}
            categories={order.categories}
            onMoveCategory={mode === 'shop' ? order.move : undefined}
          />
        </>
      )}
    </section>
  )
}

/**
 * One card per shopping day of the plan. A day with nothing to buy is
 * dashed and muted, but opens too, so extra items can be added to it.
 */
function DayCards({
  lists,
  selectedId,
  onSelect
}: {
  lists: ShoppingList[]
  selectedId: string
  onSelect: (listId: string) => void
}) {
  const { t } = useTranslation()
  return (
    <nav
      aria-label={t('shopping.page.daysLabel')}
      className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1"
    >
      {lists.map((list) => {
        const active = list.id === selectedId
        const empty = list.items.length === 0
        return (
          <button
            key={list.id}
            type="button"
            aria-current={active ? 'true' : undefined}
            onClick={() => onSelect(list.id)}
            className={cn(
              'grid shrink-0 cursor-pointer gap-0.5 rounded-lg border px-3 py-2 text-left text-sm outline-none transition-colors focus-visible:ring-[3px] focus-visible:ring-ring/50',
              active
                ? 'border-primary bg-primary text-primary-foreground'
                : empty
                  ? 'border-dashed bg-transparent text-muted-foreground hover:bg-accent'
                  : 'bg-background hover:bg-accent'
            )}
          >
            <span className="font-medium">
              {formatShoppingDay(list.shoppingDay)}
            </span>
            <span
              className={cn(
                'text-xs',
                active ? 'text-primary-foreground/80' : 'text-muted-foreground'
              )}
            >
              {listTitle(list)} · {listState(list)}
            </span>
          </button>
        )
      })}
    </nav>
  )
}

/**
 * One list. In Lista it's read-only: what's left to buy, with Flytta and
 * Lägg till vara. In Handla, a check puts an item in the shared basket.
 */
function ListView({
  mode,
  me,
  onFinished,
  list,
  otherLists,
  categories,
  onMoveCategory
}: {
  mode: 'list' | 'shop'
  /** The signed-in member, to tell the others shopping the list. */
  me: string | undefined
  /** After Handla klart: back to Lista. */
  onFinished: () => void
  list: ShoppingList
  otherLists: ShoppingList[]
  categories: StoreCategory[]
  /** Changes the store order (#170): in Handla, not in Lista. */
  onMoveCategory?: (id: string, targetId: string) => void
}) {
  const { t } = useTranslation()
  const change = useShoppingOp()
  const finishShop = useFinishShop()
  const [finishing, setFinishing] = useState<'mine' | 'everyone' | null>(null)
  const [adding, setAdding] = useState(false)
  const grouped = groupItems(list.items, categories)
  const readOnly = mode === 'list'
  const others = othersShopping(list, me)

  const setStatus = (item: ShoppingItem, status: ShoppingItemStatus) =>
    change.mutate({
      type: 'status',
      listId: list.id,
      itemId: item.id,
      status
    })
  const move = (item: ShoppingItem) => (
    <MoveButton
      name={item.name}
      otherLists={otherLists}
      onMove={(toListId) =>
        change.mutate({
          type: 'move',
          listId: list.id,
          itemId: item.id,
          toListId
        })
      }
    />
  )
  const row = (item: ShoppingItem, onToggle: () => void, extra?: ReactNode) => (
    <ItemRow
      key={item.id}
      readOnly={readOnly}
      name={item.name}
      extra={isExtraItem(item)}
      boughtBefore={item.previouslyBought === true}
      amount={formatAmount(amountToBuy(item), item.unit)}
      status={item.status}
      onToggle={onToggle}
    >
      {extra}
    </ItemRow>
  )
  const atHomeWaiting = grouped.haveAtHome.length
  const canFinish =
    !readOnly && grouped.inBasket.length + grouped.nextTime.length > 0
  const finish = (forEveryone: boolean) => {
    finishShop({
      type: 'finish',
      listId: list.id,
      inBasket: grouped.inBasket.map((item) => item.id),
      forEveryone,
      by: me
    })
    setFinishing(null)
    onFinished()
  }

  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="grid gap-1">
          <h2 className="font-medium text-lg">
            {t('shopping.list.heading', {
              title: listTitle(list),
              day: formatShoppingDay(list.shoppingDay)
            })}
          </h2>
          <p className="text-muted-foreground text-sm">
            {t(
              list.planId === null
                ? 'shopping.list.descriptionNoPlan'
                : list.kind === 'big'
                  ? 'shopping.list.descriptionBig'
                  : 'shopping.list.descriptionPerishables',
              {
                period: formatPeriod(list.firstDay, list.lastDay)
              }
            )}{' '}
            {readOnly
              ? t('shopping.list.hintList')
              : t('shopping.list.hintShop')}
          </p>
        </div>
        {/* Handla klart sits up here, so a long list doesn't hide it (#81
            review). */}
        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            onClick={() => setAdding(true)}
          >
            <PlusIcon />
            {t('shopping.list.addItem')}
          </Button>
          {canFinish ? (
            <Button onClick={() => setFinishing('mine')}>
              <CheckIcon />
              {t('shopping.list.finish')}
            </Button>
          ) : null}
          {/* Someone else is still shopping the list: finish the shared
              basket for everyone, e.g. for one who left without pressing
              Handla klart (#168). */}
          {!readOnly && others.length > 0 ? (
            <Button
              variant="outline"
              onClick={() => setFinishing('everyone')}
            >
              <UsersIcon />
              {t('shopping.list.finishForEveryone')}
            </Button>
          ) : null}
        </div>
      </div>

      {readOnly && grouped.inBasket.length > 0 ? (
        <p
          role="status"
          className="flex items-start gap-2 rounded-lg bg-muted px-4 py-3 text-sm"
        >
          <ShoppingCartIcon className="mt-0.5 size-4 shrink-0" />
          <span>{basketNotice(grouped.inBasket.length, others)}</span>
        </p>
      ) : null}

      {list.items.length === 0 ? (
        <p className="text-muted-foreground">
          {list.finished
            ? t('shopping.list.allBought')
            : t('shopping.list.nothingThisDay')}{' '}
          {t('shopping.list.addIfNeeded')}
        </p>
      ) : grouped.toBuy.length === 0 ? (
        <p className="font-medium">{t('shopping.list.nothingLeft')}</p>
      ) : (
        <CategoryGroups
          onMove={onMoveCategory}
          groups={grouped.toBuy.map((group) => ({
            categoryId: group.categoryId,
            title: group.category,
            children: group.items.map((item) =>
              row(
                item,
                () => setStatus(item, 'inBasket'),
                <>
                  {readOnly ? null : (
                    <QuickButton
                      label={t('shopping.list.nextTime')}
                      ariaLabel={t('shopping.list.nextTimeLabel', {
                        name: item.name
                      })}
                      icon={<ClockIcon />}
                      onClick={() => setStatus(item, 'nextTime')}
                    />
                  )}
                  {move(item)}
                </>
              )
            )
          }))}
        />
      )}

      {atHomeWaiting > 0 ? (
        <p className="text-muted-foreground text-sm">
          {t('shopping.list.atHomeWaiting', {
            count: atHomeWaiting
          })}
        </p>
      ) : null}

      {grouped.nextTime.length > 0 ? (
        <StatusSection
          title={t('shopping.list.nextTimeTitle', {
            items: grouped.nextTime.length
          })}
          description={
            readOnly
              ? t('shopping.list.nextTimeDescriptionList')
              : t('shopping.list.nextTimeDescriptionShop')
          }
        >
          {grouped.nextTime.map((item) =>
            row(item, () => setStatus(item, 'toBuy'), move(item))
          )}
        </StatusSection>
      ) : null}

      {/* The shared basket: everyone's ticks (#168). Lista only counts it. */}
      {!readOnly && grouped.inBasket.length > 0 ? (
        <StatusSection
          title={t('shopping.list.inBasketTitle', {
            items: grouped.inBasket.length
          })}
        >
          {grouped.inBasket.map((item) =>
            row(item, () => setStatus(item, 'toBuy'))
          )}
        </StatusSection>
      ) : null}

      <ConfirmDialog
        open={finishing !== null}
        onOpenChange={(open) => {
          if (!open) setFinishing(null)
        }}
        title={
          finishing === 'everyone'
            ? t('shopping.finish.titleForEveryone')
            : t('shopping.finish.title')
        }
        description={
          finishing === 'everyone'
            ? finishForEveryoneDescription(grouped, others)
            : finishDescription(grouped, others)
        }
        confirmLabel={
          finishing === 'everyone'
            ? t('shopping.list.finishForEveryone')
            : t('shopping.list.finish')
        }
        onConfirm={() => finish(finishing === 'everyone')}
      />

      <ExtraItemDrawer
        open={adding}
        onOpenChange={setAdding}
        list={list}
        categories={categories}
        onAdd={(item) =>
          change.mutate({
            type: 'add',
            listId: list.id,
            item
          })
        }
      />
    </div>
  )
}

/** Bought before, back on the list in case it went stale (#81). */
function boughtBefore(row: InventoryRow): boolean {
  return row.entries.every(({ item }) => item.previouslyBought === true)
}

/** Lista's line about the shared basket (#168). */
function basketNotice(inBasket: number, others: Shopper[]): string {
  return others.length > 0
    ? t('shopping.list.basketNoticeOthers', {
        names: formatNames(others),
        count: inBasket
      })
    : t('shopping.list.basketNotice', {
        count: inBasket
      })
}

function finishDescription(
  grouped: ReturnType<typeof groupItems>,
  others: Shopper[]
): string {
  // Someone else is still in the store: the basket waits for them (#168).
  if (others.length > 0) {
    return t('shopping.finish.othersStillShopping', {
      names: formatNames(others)
    })
  }
  return basketDescription(grouped)
}

function finishForEveryoneDescription(
  grouped: ReturnType<typeof groupItems>,
  others: Shopper[]
): string {
  return `${t('shopping.finish.forEveryone', {
    names: formatNames(others)
  })} ${basketDescription(grouped)}`
}

/** What finishing the basket does to the list. */
function basketDescription({
  inBasket,
  nextTime,
  haveAtHome,
  toBuy
}: ReturnType<typeof groupItems>): string {
  const parts: string[] = []
  if (inBasket.length > 0) {
    parts.push(
      t('shopping.finish.inBasket', {
        count: inBasket.length
      })
    )
  }
  if (nextTime.length > 0) {
    parts.push(
      t('shopping.finish.nextTime', {
        count: nextTime.length
      })
    )
  }
  const left =
    toBuy.reduce((sum, group) => sum + group.items.length, 0) +
    haveAtHome.length
  if (left === 0 && nextTime.length === 0) {
    parts.push(t('shopping.finish.nothingLeft'))
  } else if (left > 0) {
    parts.push(
      t('shopping.finish.left', {
        count: left
      })
    )
  }
  return parts.join(' ')
}

/** Every list at once, one row per ingredient with the total amount. */
function InventoryView({
  lists,
  categories,
  onMoveCategory,
  onDone
}: {
  lists: ShoppingList[]
  categories: StoreCategory[]
  /** Changes the store order (#170). */
  onMoveCategory: (id: string, targetId: string) => void
  onDone: () => void
}) {
  const { t } = useTranslation()
  const change = useShoppingOp()
  const [confirming, setConfirming] = useState(false)
  const [editing, setEditing] = useState<string | null>(null)
  const [removing, setRemoving] = useState<InventoryRow | null>(null)
  const { toBuy, haveAtHome } = inventoryRows(lists, categories)
  const partial = toBuy.flatMap((group) =>
    group.rows.filter((row) => row.atHomeAmount !== null)
  )

  const setStatus = (row: InventoryRow, status: ShoppingItemStatus) => {
    for (const { list, item } of row.entries) {
      change.mutate({
        type: 'status',
        listId: list.id,
        itemId: item.id,
        status
      })
    }
  }
  const setAtHome = (row: InventoryRow, amount: number | null) => {
    for (const { entry, amount: share } of shareAtHome(row, amount)) {
      change.mutate({
        type: 'atHome',
        listId: entry.list.id,
        itemId: entry.item.id,
        amount: share
      })
    }
  }
  const toConfirm = haveAtHome.length + partial.length

  return (
    <div className="grid gap-6">
      <div className="grid gap-1">
        <h2 className="font-medium text-lg">{t('shopping.inventory.title')}</h2>
        <p className="text-muted-foreground text-sm">
          {t('shopping.inventory.description')}
        </p>
      </div>

      {toBuy.length === 0 ? (
        <p className="font-medium">{t('shopping.inventory.nothingLeft')}</p>
      ) : (
        <CategoryGroups
          onMove={onMoveCategory}
          groups={toBuy.map((group) => ({
            categoryId: group.categoryId,
            title: group.category,
            children: group.rows.map((row) => (
              <InventoryItem
                key={row.key}
                row={row}
                editing={editing === row.key}
                onEdit={(open) => setEditing(open ? row.key : null)}
                onAllAtHome={() => setStatus(row, 'haveAtHome')}
                onPartAtHome={(amount) => {
                  setAtHome(row, amount)
                  setEditing(null)
                }}
                onRemove={() => setRemoving(row)}
              />
            ))
          }))}
        />
      )}

      {haveAtHome.length > 0 ? (
        <StatusSection
          title={t('shopping.inventory.atHomeTitle', {
            items: haveAtHome.length
          })}
        >
          {haveAtHome.map((row) => (
            <ItemRow
              key={row.key}
              name={row.name}
              extra={row.entries.every(({ item }) => isExtraItem(item))}
              boughtBefore={boughtBefore(row)}
              amount={formatAmount(row.amount, row.unit)}
              status="haveAtHome"
              tags={row.entries.map(({ list }) => list)}
              onToggle={() => setStatus(row, 'toBuy')}
            />
          ))}
        </StatusSection>
      ) : null}

      {toConfirm > 0 ? (
        <div className="flex justify-end">
          <Button onClick={() => setConfirming(true)}>
            <ClipboardCheckIcon />
            {t('shopping.inventory.confirm')}
          </Button>
        </div>
      ) : null}

      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title={t('shopping.inventory.confirmTitle')}
        description={[
          haveAtHome.length > 0
            ? t('shopping.inventory.confirmAtHome', {
                count: haveAtHome.length
              })
            : '',
          partial.length > 0
            ? t('shopping.inventory.confirmPartial', {
                count: partial.length
              })
            : ''
        ]
          .filter(Boolean)
          .join(' ')}
        confirmLabel={t('shopping.inventory.confirmLabel')}
        onConfirm={() => {
          change.mutate({
            type: 'confirmInventory'
          })
          setConfirming(false)
          onDone()
        }}
      />

      <ConfirmDialog
        open={removing !== null}
        onOpenChange={(open) => {
          if (!open) setRemoving(null)
        }}
        title={
          removing
            ? t('shopping.inventory.removeTitle', {
                name: removing.name
              })
            : t('shopping.inventory.removeTitleNoName')
        }
        description={
          (removing?.entries.length ?? 0) > 1
            ? t('shopping.inventory.removeDescriptionAll')
            : t('shopping.inventory.removeDescription')
        }
        confirmLabel={t('common.remove')}
        destructive
        onConfirm={() => {
          for (const { list, item } of removing?.entries ?? []) {
            change.mutate({
              type: 'remove',
              listId: list.id,
              itemId: item.id
            })
          }
          setRemoving(null)
        }}
      />
    </div>
  )
}

function InventoryItem({
  row,
  editing,
  onEdit,
  onAllAtHome,
  onPartAtHome,
  onRemove
}: {
  row: InventoryRow
  editing: boolean
  onEdit: (open: boolean) => void
  onAllAtHome: () => void
  onPartAtHome: (amount: number | null) => void
  /** Removes a free-text row from every list it's on. */
  onRemove: () => void
}) {
  const { t } = useTranslation()
  const extra = row.entries.every(({ item }) => isExtraItem(item))
  const left =
    row.amount === null
      ? null
      : Math.max(row.amount - (row.atHomeAmount ?? 0), 0)
  const { unit } = row
  return (
    <ItemRow
      name={row.name}
      extra={extra}
      boughtBefore={boughtBefore(row)}
      amount={formatAmount(left, unit)}
      note={
        row.atHomeAmount !== null
          ? t('shopping.inventory.atHomeNote', {
              amount: formatAmount(row.atHomeAmount, unit)
            })
          : undefined
      }
      status="toBuy"
      tags={row.entries.map(({ list }) => list)}
      onToggle={onAllAtHome}
      below={
        editing && row.amount !== null && unit !== null ? (
          <PartForm
            unit={unitShort(unit)}
            max={row.amount}
            initial={row.atHomeAmount}
            onSave={onPartAtHome}
            onCancel={() => onEdit(false)}
          />
        ) : null
      }
    >
      {row.amount !== null && unit !== null && !editing ? (
        <QuickButton
          label={t('shopping.inventory.part')}
          ariaLabel={t('shopping.inventory.partLabel', {
            name: row.name
          })}
          icon={<PackageOpenIcon />}
          onClick={() => onEdit(true)}
        />
      ) : null}
      {extra && !editing ? (
        <Button
          variant="ghost"
          size="icon"
          className="size-8 text-muted-foreground"
          aria-label={t('shopping.inventory.removeItem', {
            name: row.name
          })}
          title={t('shopping.inventory.removeItem', {
            name: row.name
          })}
          onClick={onRemove}
        >
          <Trash2Icon />
        </Button>
      ) : null}
    </ItemRow>
  )
}

/** How much is at home, edited right in the row. */
function PartForm({
  unit,
  max,
  initial,
  onSave,
  onCancel
}: {
  unit: string
  max: number
  initial: number | null
  onSave: (amount: number | null) => void
  onCancel: () => void
}) {
  const { t } = useTranslation()
  const form = useForm({
    defaultValues: {
      amount: initial === null ? '' : String(initial)
    },
    onSubmit: ({ value }) => {
      const amount = Number(value.amount.replace(',', '.'))
      onSave(value.amount.trim() === '' || amount === 0 ? null : amount)
    }
  })
  return (
    <form
      className="flex flex-wrap items-start gap-2 px-4 pb-3"
      onSubmit={(event) => {
        event.preventDefault()
        void form.handleSubmit()
      }}
    >
      <form.Field
        name="amount"
        validators={{
          onSubmit: ({ value }) => {
            if (value.trim() === '') return undefined
            const amount = Number(value.replace(',', '.'))
            if (!Number.isFinite(amount) || amount < 0) {
              return t('shopping.partForm.invalid')
            }
            if (amount >= max) {
              return t('shopping.partForm.tooMuch')
            }
            return undefined
          }
        }}
      >
        {(field) => (
          <NumberField
            field={field}
            label={t('shopping.partForm.label')}
            unit={unit}
            inputMode="decimal"
            assistiveText={t('shopping.partForm.assistive')}
            className="w-44"
          />
        )}
      </form.Field>
      <div className="flex gap-2 pt-6">
        <Button
          type="submit"
          size="sm"
        >
          {t('common.save')}
        </Button>
        <Button
          variant="ghost"
          size="sm"
          onClick={onCancel}
        >
          {t('common.cancel')}
        </Button>
      </div>
    </form>
  )
}

function ModeSwitch({
  mode,
  onChange
}: {
  mode: Mode
  onChange: (mode: Mode) => void
}) {
  const { t } = useTranslation()
  const options: {
    value: Mode
    label: string
  }[] = [
    {
      value: 'list',
      label: t('shopping.mode.list')
    },
    {
      value: 'shop',
      label: t('shopping.mode.shop')
    },
    {
      value: 'inventory',
      label: t('shopping.mode.inventory')
    }
  ]
  return (
    <fieldset className="inline-flex rounded-lg border p-0.5">
      <legend className="sr-only">{t('shopping.mode.legend')}</legend>
      {options.map((option) => (
        <label
          key={option.value}
          className={cn(
            'cursor-pointer rounded-md px-3 py-1 font-medium text-sm transition-colors has-focus-visible:ring-[3px] has-focus-visible:ring-ring/50',
            mode === option.value
              ? 'bg-primary text-primary-foreground'
              : 'text-muted-foreground hover:text-foreground'
          )}
        >
          <input
            type="radio"
            name="shopping-mode"
            className="sr-only"
            checked={mode === option.value}
            onChange={() => onChange(option.value)}
          />
          {option.label}
        </label>
      ))}
    </fieldset>
  )
}

function StatusSection({
  title,
  description,
  children
}: {
  title: string
  description?: string
  children: ReactNode
}) {
  return (
    <section
      aria-label={title}
      className="grid gap-2 sm:max-w-[calc(50%-0.75rem)]"
    >
      <h3 className="font-medium text-muted-foreground text-sm uppercase tracking-wide">
        {title}
      </h3>
      {description ? (
        <p className="text-muted-foreground text-sm">{description}</p>
      ) : null}
      <ul className="divide-y rounded-lg border">{children}</ul>
    </section>
  )
}

const STATUS_ICONS: Record<
  Exclude<ShoppingItemStatus, 'toBuy'>,
  typeof CheckIcon
> = {
  inBasket: CheckIcon,
  haveAtHome: HouseIcon,
  nextTime: ClockIcon
}

/**
 * A row: the check (the whole name is the tap target), the amount, which
 * lists it's on, then quick buttons, and anything edited in the row below.
 */
function ItemRow({
  readOnly = false,
  name,
  extra = false,
  boughtBefore = false,
  amount,
  note,
  status,
  tags,
  onToggle,
  children,
  below
}: {
  /**
   * Lista (#168): no check. An item left for next time shows its clock as
   * in Handla; one to buy shows nothing in front of the name.
   */
  readOnly?: boolean
  name: string
  /** A free-text item, added by hand: a small receipt before the name. */
  extra?: boolean
  /**
   * Bought before for a dinner that moved to later (#81): a line under the
   * name asks to check that it's still good.
   */
  boughtBefore?: boolean
  amount: string
  /** Muted, after the amount, e.g. "800 g hemma". */
  note?: string
  status: ShoppingItemStatus
  /** The lists an inventory row adds up. */
  tags?: ShoppingList[]
  onToggle: () => void
  children?: ReactNode
  below?: ReactNode
}) {
  const { t } = useTranslation()
  const done = status !== 'toBuy'
  const Icon = status === 'toBuy' ? null : STATUS_ICONS[status]
  const check = (
    <span
      aria-hidden
      className={cn(
        'flex size-5 shrink-0 items-center justify-center rounded border',
        done
          ? 'border-primary bg-primary text-primary-foreground'
          : 'border-input'
      )}
    >
      {Icon ? <Icon className="size-3.5" /> : null}
    </span>
  )
  const text = (
    <span className="grid min-w-0 gap-1">
      <span className="flex min-w-0 items-center gap-2">
        {extra ? (
          <ReceiptTextIcon
            aria-hidden
            className="size-4 shrink-0 text-muted-foreground"
          >
            <title>{t('shopping.item.extraTitle')}</title>
          </ReceiptTextIcon>
        ) : null}
        <span
          className={cn(
            'min-w-0 truncate',
            done && 'text-muted-foreground line-through'
          )}
        >
          {name}
        </span>
        {extra ? (
          <span className="sr-only">{t('shopping.item.extraSrOnly')}</span>
        ) : null}
        {amount ? (
          <span className="shrink-0 text-muted-foreground text-sm tabular-nums">
            {amount}
          </span>
        ) : null}
        {note ? (
          <span className="shrink-0 text-muted-foreground text-xs">
            ({note})
          </span>
        ) : null}
      </span>
      {boughtBefore ? (
        <span className="flex items-center gap-1 text-amber-700 text-xs dark:text-amber-400">
          <HistoryIcon
            aria-hidden
            className="size-3.5 shrink-0"
          />
          {t('shopping.item.boughtBefore')}
        </span>
      ) : null}
      {tags && tags.length > 0 ? (
        <span className="flex flex-wrap gap-1">
          {tags.map((list) => (
            <span
              key={list.id}
              className="rounded-full bg-muted px-1.5 py-0.5 text-muted-foreground text-xs"
            >
              {shortListTitle(list)}
            </span>
          ))}
        </span>
      ) : null}
    </span>
  )
  return (
    <li>
      <div className="flex items-center gap-1 pr-1.5">
        {readOnly ? (
          <div className="flex min-h-12 min-w-0 flex-1 items-center gap-3 py-2 pl-4">
            {done ? check : null}
            {text}
          </div>
        ) : (
          <label className="flex min-h-12 min-w-0 flex-1 cursor-pointer items-center gap-3 py-2 pl-4 has-focus-visible:ring-[3px] has-focus-visible:ring-ring/50">
            <input
              type="checkbox"
              className="sr-only"
              checked={done}
              onChange={onToggle}
            />
            {check}
            {text}
          </label>
        )}
        {children}
      </div>
      {below}
    </li>
  )
}

function QuickButton({
  label,
  ariaLabel,
  icon,
  onClick
}: {
  label: string
  ariaLabel: string
  icon: ReactNode
  onClick?: () => void
}) {
  return (
    <Button
      variant="ghost"
      size="sm"
      className="px-2 text-muted-foreground"
      aria-label={ariaLabel}
      title={ariaLabel}
      onClick={onClick}
    >
      {icon}
      <span className="hidden sm:inline">{label}</span>
    </Button>
  )
}

/**
 * Moves an item to another of the plan's lists at once: straight there
 * when there's only one, otherwise from a menu of them.
 */
function MoveButton({
  name,
  otherLists,
  onMove
}: {
  name: string
  otherLists: ShoppingList[]
  onMove: (toListId: string) => void
}) {
  const { t } = useTranslation()
  if (otherLists.length === 0) return null
  if (otherLists.length === 1) {
    const [other] = otherLists
    return (
      <QuickButton
        label={shortListTitle(other)}
        ariaLabel={t('shopping.move.toList', {
          name,
          list: listTitle(other)
        })}
        icon={<ArrowRightIcon />}
        onClick={() => onMove(other.id)}
      />
    )
  }
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          size="sm"
          className="px-2 text-muted-foreground"
          aria-label={t('shopping.move.toAnother', {
            name
          })}
          title={t('shopping.move.toAnother', {
            name
          })}
        >
          <ArrowRightIcon />
          <span className="hidden sm:inline">{t('shopping.move.label')}</span>
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        {otherLists.map((other) => (
          <DropdownMenuItem
            key={other.id}
            onSelect={() => onMove(other.id)}
          >
            {listTitle(other)}
            <span className="ml-auto pl-4 text-muted-foreground text-xs">
              {formatShoppingDay(other.shoppingDay)}
            </span>
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
