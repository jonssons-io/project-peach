import { useForm } from '@tanstack/react-form'
import {
  ChevronDownIcon,
  ChevronRightIcon,
  PencilIcon,
  PlusIcon,
  Trash2Icon
} from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { DroppedChangesNotice } from '@/api/DroppedChangesNotice'
import { ConfirmDialog } from '@/components/dialog/ConfirmDialog'
import { DrawerShell } from '@/components/drawer/DrawerShell'
import { CheckboxField } from '@/components/form/CheckboxField'
import { NumberField } from '@/components/form/NumberField'
import { SelectField } from '@/components/form/SelectField'
import { TextField } from '@/components/form/TextField'
import { Button } from '@/components/ui/button'
import type { BaseUnit, StoreCategory } from '@/features/ingredients/api'
import { baseUnits, uncategorised } from '@/features/ingredients/labels'
import { t } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import type { ExtraItemInput, ShoppingList } from './api'
import { CategoryPickerField } from './CategoryPickerField'
import { formatShoppingDay, listTitle } from './labels'
import { UsualItemForm } from './UsualItemForm'
import {
  sameUsualName,
  type UsualItem,
  useUsualItems,
  useUsualOp
} from './usual-api'

export const MAX_NAME_LENGTH = 100
export const MAX_AMOUNT = 100_000

type FormValues = {
  name: string
  /** Kept as text while editing; empty for no amount. */
  amount: string
  unit: BaseUnit
  /** Empty for none. */
  storeCategoryId: string
  /** Also keep it as a usual item (#243). */
  saveAsUsual: boolean
}

const EMPTY: FormValues = {
  name: '',
  amount: '',
  unit: 'pieces',
  storeCategoryId: '',
  saveAsUsual: false
}

function parseAmount(value: string): number {
  return Number(value.trim().replace(',', '.'))
}

export function amountError(value: string): string | undefined {
  if (value.trim() === '') return undefined
  const amount = parseAmount(value)
  if (!Number.isFinite(amount) || amount <= 0 || amount > MAX_AMOUNT) {
    return t('shopping.extraItem.amountInvalid', {
      max: MAX_AMOUNT.toLocaleString('sv')
    })
  }
  return undefined
}

/** The form's values as a new item; the unit only goes with an amount. */
export function toExtraItem(values: FormValues, id: string): ExtraItemInput {
  const hasAmount = values.amount.trim() !== ''
  return {
    id,
    name: values.name.trim(),
    amount: hasAmount ? parseAmount(values.amount) : null,
    unit: hasAmount ? values.unit : null,
    storeCategoryId: values.storeCategoryId || null
  }
}

/** The usual items already on `list`, by name, ignoring case (#243). */
export function usualOnList(
  list: ShoppingList,
  usual: UsualItem[]
): Set<string> {
  return new Set(
    usual
      .filter((item) =>
        list.items.some((row) => sameUsualName(row.name, item.name))
      )
      .map((item) => item.id)
  )
}

/** A usual item as a new extra item: its name and category, and the amount picked. */
export function usualToExtraItem(
  item: UsualItem,
  id: string,
  quantity: PickedQuantity = {
    amount: '',
    unit: defaultUnit(item)
  }
): ExtraItemInput {
  const hasAmount = quantity.amount.trim() !== ''
  return {
    id,
    name: item.name,
    amount: hasAmount ? parseAmount(quantity.amount) : null,
    unit: hasAmount ? quantity.unit : null,
    storeCategoryId: item.storeCategoryId
  }
}

/**
 * How much of a ticked usual item to buy this time. A usual item itself has
 * no amount: it's chosen when it goes on a list, and not kept. Its unit starts
 * as the item's default unit and can be changed for this time only.
 */
export type PickedQuantity = {
  /** Kept as text while editing; empty for no amount. */
  amount: string
  unit: BaseUnit
}

/** The unit shown when nothing else is picked: the item's own, else pieces. */
export function defaultUnit(item?: UsualItem): BaseUnit {
  return item?.unit ?? 'pieces'
}

type ExtraItemDrawerProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  /**
   * The list the items go on. Without one the drawer only manages the usual
   * items (add, change, remove): there's nothing to tick them onto.
   */
  list?: ShoppingList
  /** In the store's order. */
  categories: StoreCategory[]
  onAdd?: (item: ExtraItemInput) => void
}

type View =
  | {
      kind: 'browse'
    }
  | {
      /** A new item, with what was typed in the search field. */
      kind: 'new'
      name: string
    }
  | {
      kind: 'edit'
      item: UsualItem
    }

/**
 * Lägg till vara, and the one place for usual items (#243): search the
 * household's usual items, tick several onto the open list, or type a new
 * item. Usual items are also added, changed and removed here. Saved at once,
 * and offline it waits on the phone like every other change.
 */
export function ExtraItemDrawer({
  open,
  onOpenChange,
  list,
  categories,
  onAdd
}: ExtraItemDrawerProps) {
  const { t } = useTranslation()
  return (
    <DrawerShell
      open={open}
      onOpenChange={onOpenChange}
      title={list ? t('shopping.extraItem.title') : t('shopping.usual.title')}
      description={
        list
          ? t('shopping.extraItem.description', {
              list: listTitle(list).toLocaleLowerCase('sv'),
              day: formatShoppingDay(list.shoppingDay)
            })
          : t('shopping.usual.description')
      }
    >
      {open ? (
        <>
          {/* A usual-item change someone else's change made impossible is
              told here too, while the drawer covers the page (#314). */}
          <div className="px-4 empty:hidden">
            <DroppedChangesNotice />
          </div>
          <DrawerBody
            list={list}
            categories={categories}
            onClose={() => onOpenChange(false)}
            onAdd={onAdd}
          />
        </>
      ) : null}
    </DrawerShell>
  )
}

/** The groups the usual items are shown in: store order, none last. */
export function groupUsualItems(
  items: UsualItem[],
  categories: StoreCategory[],
  onList: Set<string>
): {
  key: string
  name: string | null
  items: UsualItem[]
}[] {
  const sorted = (group: UsualItem[]) => [
    ...group.filter((item) => !onList.has(item.id)),
    ...group.filter((item) => onList.has(item.id))
  ]
  const groups = categories.map((category) => ({
    key: category.id,
    name: category.name as string | null,
    items: sorted(items.filter((item) => item.storeCategoryId === category.id))
  }))
  const known = new Set(categories.map((category) => category.id))
  groups.push({
    key: '',
    name: null,
    items: sorted(
      items.filter(
        (item) =>
          item.storeCategoryId === null || !known.has(item.storeCategoryId)
      )
    )
  })
  return groups.filter((group) => group.items.length > 0)
}

/** Groups start collapsed when the list is longer than this. */
export const COLLAPSE_ABOVE = 8

function DrawerBody({
  list,
  categories,
  onClose,
  onAdd
}: {
  list?: ShoppingList
  categories: StoreCategory[]
  onClose: () => void
  onAdd?: (item: ExtraItemInput) => void
}) {
  const { t } = useTranslation()
  const { query, items: usual } = useUsualItems()
  const usualChange = useUsualOp()
  const [view, setView] = useState<View>({
    kind: 'browse'
  })
  const [search, setSearch] = useState('')
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const [quantities, setQuantities] = useState<Map<string, PickedQuantity>>(
    new Map()
  )
  const quantityOf = (id: string): PickedQuantity =>
    quantities.get(id) ?? {
      amount: '',
      unit: defaultUnit(usual.find((item) => item.id === id))
    }
  const setQuantity = (id: string, change: Partial<PickedQuantity>) =>
    setQuantities((current) =>
      new Map(current).set(id, {
        ...quantityOf(id),
        ...change
      })
    )
  const [expanded, setExpanded] = useState<Set<string>>(new Set())
  const [removing, setRemoving] = useState<UsualItem | null>(null)
  const browse = () =>
    setView({
      kind: 'browse'
    })

  if (view.kind === 'new' && list) {
    return (
      <ExtraItemForm
        key="new"
        categories={categories}
        initialName={view.name}
        onCancel={browse}
        onSubmit={(item) => {
          onAdd?.(item)
          onClose()
        }}
      />
    )
  }
  if (view.kind === 'new' || view.kind === 'edit') {
    const editing = view.kind === 'edit' ? view.item : undefined
    return (
      <UsualItemForm
        key={editing?.id ?? 'new'}
        item={editing}
        initialName={view.kind === 'new' ? view.name : undefined}
        items={usual}
        categories={categories}
        onCancel={browse}
        onSubmit={(input) => {
          usualChange.mutate(
            editing
              ? {
                  type: 'update',
                  id: editing.id,
                  input
                }
              : {
                  type: 'create',
                  // Made here, so it can be changed before it is sent.
                  item: {
                    id: crypto.randomUUID(),
                    ...input
                  }
                }
          )
          browse()
        }}
      />
    )
  }

  const onList = list ? usualOnList(list, usual) : new Set<string>()
  const term = search.trim().toLocaleLowerCase('sv')
  const matching = usual.filter((item) =>
    item.name.toLocaleLowerCase('sv').includes(term)
  )
  const groups = groupUsualItems(matching, categories, onList)
  const collapsible = term === '' && usual.length > COLLAPSE_ABOVE
  const exact = usual.some((item) => sameUsualName(item.name, search))

  const addPicked = () => {
    for (const item of usual) {
      if (picked.has(item.id) && !onList.has(item.id)) {
        onAdd?.(
          usualToExtraItem(item, crypto.randomUUID(), quantityOf(item.id))
        )
      }
    }
    onClose()
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="grid flex-1 content-start gap-4 overflow-y-auto p-4">
        <label className="grid gap-1.5 font-medium text-sm">
          {t('shopping.usual.searchLabel')}
          <input
            type="search"
            value={search}
            maxLength={MAX_NAME_LENGTH}
            placeholder={t('shopping.usual.searchPlaceholder')}
            onChange={(event) => setSearch(event.target.value)}
            className="h-9 rounded-md border bg-background px-3 font-normal text-sm outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
          />
        </label>

        {term !== '' && !exact ? (
          <Button
            variant="outline"
            className="justify-self-start"
            onClick={() =>
              setView({
                kind: 'new',
                name: search.trim()
              })
            }
          >
            <PlusIcon />
            {list
              ? t('shopping.usual.newItem', {
                  name: search.trim()
                })
              : t('shopping.usual.newUsual', {
                  name: search.trim()
                })}
          </Button>
        ) : null}

        {query.isPending ? (
          <p className="text-muted-foreground text-sm">{t('common.loading')}</p>
        ) : query.isError && !query.data ? (
          <p
            role="alert"
            className="text-sm"
          >
            {t('shopping.usual.loadFailed')}
          </p>
        ) : usual.length === 0 ? (
          <div className="grid gap-1 rounded-lg border border-dashed p-4 text-sm">
            <p className="font-medium">{t('shopping.usual.empty')}</p>
            <p className="text-muted-foreground">
              {list
                ? t('shopping.usual.emptyOnList')
                : t('shopping.usual.emptyDescription')}
            </p>
            {!list ? (
              <Button
                className="mt-2 justify-self-start"
                onClick={() =>
                  setView({
                    kind: 'new',
                    name: ''
                  })
                }
              >
                <PlusIcon />
                {t('shopping.usual.add')}
              </Button>
            ) : null}
          </div>
        ) : (
          <div className="grid gap-3">
            {groups.map((group) => {
              const open = !collapsible || expanded.has(group.key)
              return (
                <section
                  key={group.key}
                  className="grid gap-1"
                >
                  <button
                    type="button"
                    disabled={!collapsible}
                    aria-expanded={open}
                    onClick={() =>
                      setExpanded((current) => {
                        const next = new Set(current)
                        if (next.has(group.key)) next.delete(group.key)
                        else next.add(group.key)
                        return next
                      })
                    }
                    className="flex items-center gap-1.5 text-left font-medium text-muted-foreground text-xs uppercase tracking-wide"
                  >
                    {collapsible ? (
                      open ? (
                        <ChevronDownIcon className="size-4" />
                      ) : (
                        <ChevronRightIcon className="size-4" />
                      )
                    ) : null}
                    {group.name ?? uncategorised()}
                    <span className="font-normal normal-case">
                      ({group.items.length})
                    </span>
                  </button>
                  {open ? (
                    <ul className="grid gap-0.5">
                      {group.items.map((item) => {
                        const already = onList.has(item.id)
                        return (
                          <li
                            key={item.id}
                            className="flex flex-wrap items-center gap-1"
                          >
                            {list ? (
                              <label
                                className={cn(
                                  'flex min-w-0 flex-1 items-center gap-3 rounded-md px-2 py-1.5 text-sm',
                                  already
                                    ? 'text-muted-foreground'
                                    : 'cursor-pointer hover:bg-accent'
                                )}
                              >
                                <input
                                  type="checkbox"
                                  className="size-4 accent-primary"
                                  disabled={already}
                                  checked={already || picked.has(item.id)}
                                  onChange={(event) =>
                                    setPicked((current) => {
                                      const next = new Set(current)
                                      if (event.target.checked)
                                        next.add(item.id)
                                      else next.delete(item.id)
                                      return next
                                    })
                                  }
                                />
                                <span className="min-w-0 flex-1 truncate">
                                  {item.name}
                                </span>
                                {already ? (
                                  <span className="shrink-0 text-xs">
                                    {t('shopping.extraItem.usualOnList')}
                                  </span>
                                ) : null}
                              </label>
                            ) : (
                              <span className="min-w-0 flex-1 truncate px-2 py-1.5 text-sm">
                                {item.name}
                              </span>
                            )}
                            <Button
                              variant="ghost"
                              size="icon"
                              aria-label={t('shopping.usual.edit', {
                                name: item.name
                              })}
                              onClick={() =>
                                setView({
                                  kind: 'edit',
                                  item
                                })
                              }
                            >
                              <PencilIcon />
                            </Button>
                            <Button
                              variant="ghost"
                              size="icon"
                              aria-label={t('shopping.usual.remove', {
                                name: item.name
                              })}
                              onClick={() => setRemoving(item)}
                            >
                              <Trash2Icon />
                            </Button>
                            {list && !already && picked.has(item.id) ? (
                              <div className="flex basis-full items-start gap-2 pr-2 pb-1 pl-9">
                                <div className="grid gap-0.5">
                                  <input
                                    inputMode="decimal"
                                    aria-label={t(
                                      'shopping.extraItem.amountLabel'
                                    )}
                                    aria-invalid={
                                      amountError(quantityOf(item.id).amount)
                                        ? true
                                        : undefined
                                    }
                                    placeholder={t(
                                      'shopping.extraItem.amountPlaceholder'
                                    )}
                                    value={quantityOf(item.id).amount}
                                    onChange={(event) =>
                                      setQuantity(item.id, {
                                        amount: event.target.value
                                      })
                                    }
                                    className="h-8 w-24 rounded-md border bg-background px-2 text-sm outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
                                  />
                                  {amountError(quantityOf(item.id).amount) ? (
                                    <p className="text-destructive text-xs">
                                      {amountError(quantityOf(item.id).amount)}
                                    </p>
                                  ) : null}
                                </div>
                                <select
                                  aria-label={t('shopping.extraItem.unitLabel')}
                                  value={quantityOf(item.id).unit}
                                  onChange={(event) =>
                                    setQuantity(item.id, {
                                      unit: event.target.value as BaseUnit
                                    })
                                  }
                                  className="h-8 rounded-md border bg-background px-2 text-sm"
                                >
                                  {baseUnits().map((unit) => (
                                    <option
                                      key={unit.value}
                                      value={unit.value}
                                    >
                                      {unit.short}
                                    </option>
                                  ))}
                                </select>
                              </div>
                            ) : null}
                          </li>
                        )
                      })}
                    </ul>
                  ) : null}
                </section>
              )
            })}
            {groups.length === 0 && term !== '' ? (
              <p className="text-muted-foreground text-sm">
                {t('shopping.usual.noMatch')}
              </p>
            ) : null}
          </div>
        )}
      </div>

      <div className="flex shrink-0 flex-wrap justify-between gap-2 border-t p-4">
        {list ? (
          <Button
            variant="outline"
            onClick={() =>
              setView({
                kind: 'new',
                name: search.trim()
              })
            }
          >
            <PlusIcon />
            {t('shopping.usual.otherItem')}
          </Button>
        ) : usual.length > 0 ? (
          <Button
            variant="outline"
            onClick={() =>
              setView({
                kind: 'new',
                name: search.trim()
              })
            }
          >
            <PlusIcon />
            {t('shopping.usual.add')}
          </Button>
        ) : (
          <span />
        )}
        <div className="flex gap-2">
          <Button
            variant="outline"
            onClick={onClose}
          >
            {list ? t('common.cancel') : t('common.close')}
          </Button>
          {list ? (
            <Button
              disabled={
                picked.size === 0 ||
                [
                  ...picked
                ].some((id) => amountError(quantityOf(id).amount))
              }
              onClick={addPicked}
            >
              {t('shopping.extraItem.usualAdd', {
                count: picked.size
              })}
            </Button>
          ) : null}
        </div>
      </div>

      <ConfirmDialog
        open={removing !== null}
        onOpenChange={(open) => {
          if (!open) setRemoving(null)
        }}
        title={t('shopping.usual.removeTitle', {
          name: removing?.name ?? ''
        })}
        description={t('shopping.usual.removeDescription', {
          name: removing?.name ?? ''
        })}
        confirmLabel={t('common.remove')}
        destructive
        onConfirm={() => {
          if (removing) {
            usualChange.mutate({
              type: 'delete',
              id: removing.id
            })
            setPicked((current) => {
              const next = new Set(current)
              next.delete(removing.id)
              return next
            })
          }
          setRemoving(null)
        }}
      />
    </div>
  )
}

export function ExtraItemForm({
  categories,
  initialName = '',
  onSubmit,
  onCancel
}: {
  categories: StoreCategory[]
  initialName?: string
  onSubmit: (item: ExtraItemInput) => void
  onCancel: () => void
}) {
  const { t } = useTranslation()
  const { items: usual } = useUsualItems()
  const usualChange = useUsualOp()
  const form = useForm({
    defaultValues: {
      ...EMPTY,
      name: initialName
    },
    onSubmit: ({ value }) => {
      const item = toExtraItem(value, crypto.randomUUID())
      // A name that already is a usual item doesn't make a duplicate.
      if (
        value.saveAsUsual &&
        !usual.some((other) => sameUsualName(other.name, item.name))
      ) {
        usualChange.mutate({
          type: 'create',
          item: {
            id: crypto.randomUUID(),
            name: item.name,
            storeCategoryId: item.storeCategoryId,
            // The unit goes with an amount, so without one there's none.
            unit: item.unit
          }
        })
      }
      onSubmit(item)
    }
  })

  return (
    <form
      noValidate
      className="flex min-h-0 flex-1 flex-col"
      onSubmit={(event) => {
        event.preventDefault()
        void form.handleSubmit()
      }}
    >
      <div className="grid flex-1 content-start gap-6 overflow-y-auto p-4">
        <form.Field
          name="name"
          validators={{
            onChange: ({ value }) => {
              if (value.trim() === '')
                return t('shopping.extraItem.nameRequired')
              if (value.trim().length > MAX_NAME_LENGTH) {
                return t('shopping.extraItem.nameTooLong', {
                  max: MAX_NAME_LENGTH
                })
              }
              return undefined
            }
          }}
        >
          {(field) => (
            <TextField
              field={field}
              label={t('shopping.extraItem.nameLabel')}
              required
              placeholder={t('shopping.extraItem.namePlaceholder')}
              assistiveText={t('shopping.extraItem.nameAssistive')}
            />
          )}
        </form.Field>

        <div className="flex flex-wrap items-start gap-3">
          <form.Field
            name="amount"
            validators={{
              onChange: ({ value }) => amountError(value)
            }}
          >
            {(field) => (
              <NumberField
                field={field}
                label={t('shopping.extraItem.amountLabel')}
                inputMode="decimal"
                placeholder={t('shopping.extraItem.amountPlaceholder')}
                assistiveText={t('shopping.extraItem.amountAssistive')}
                className="w-36"
              />
            )}
          </form.Field>
          <form.Field name="unit">
            {(field) => (
              <SelectField
                field={field}
                label={t('shopping.extraItem.unitLabel')}
                options={baseUnits().map((unit) => ({
                  value: unit.value,
                  label: unit.short
                }))}
                className="w-24"
              />
            )}
          </form.Field>
        </div>

        <form.Field name="storeCategoryId">
          {(field) => (
            <CategoryPickerField
              field={field}
              categories={categories}
            />
          )}
        </form.Field>

        <form.Field name="saveAsUsual">
          {(field) => (
            <CheckboxField
              field={field}
              label={t('shopping.extraItem.saveAsUsual')}
              assistiveText={t('shopping.extraItem.saveAsUsualAssistive')}
            />
          )}
        </form.Field>
      </div>

      <div className="flex shrink-0 justify-end gap-2 border-t p-4">
        <Button
          variant="outline"
          onClick={onCancel}
        >
          {t('common.cancel')}
        </Button>
        <form.Subscribe selector={(state) => state.canSubmit}>
          {(canSubmit) => (
            <Button
              type="submit"
              disabled={!canSubmit}
            >
              {t('common.add')}
            </Button>
          )}
        </form.Subscribe>
      </div>
    </form>
  )
}
