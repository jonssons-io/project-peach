import { useForm } from '@tanstack/react-form'
import { DrawerShell } from '@/components/drawer/DrawerShell'
import { NumberField } from '@/components/form/NumberField'
import { SelectField } from '@/components/form/SelectField'
import { TextField } from '@/components/form/TextField'
import { Button } from '@/components/ui/button'
import type { BaseUnit, StoreCategory } from '@/features/ingredients/api'
import {
  BASE_UNITS,
  sortCategories,
  UNCATEGORISED
} from '@/features/ingredients/labels'
import type { ExtraItemInput, ShoppingList } from './api'
import { formatShoppingDay, listTitle } from './labels'

export const MAX_NAME_LENGTH = 100
export const MAX_AMOUNT = 100_000

type FormValues = {
  name: string
  /** Kept as text while editing; empty for no amount. */
  amount: string
  unit: BaseUnit
  /** Empty for none. */
  storeCategoryId: string
}

const EMPTY: FormValues = {
  name: '',
  amount: '',
  unit: 'pieces',
  storeCategoryId: ''
}

function parseAmount(value: string): number {
  return Number(value.trim().replace(',', '.'))
}

export function amountError(value: string): string | undefined {
  if (value.trim() === '') return undefined
  const amount = parseAmount(value)
  if (!Number.isFinite(amount) || amount <= 0 || amount > MAX_AMOUNT) {
    return `Ange ett tal mellan 0 och ${MAX_AMOUNT.toLocaleString('sv')}, eller lämna tomt.`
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

type ExtraItemDrawerProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** The list the item goes on. */
  list: ShoppingList
  categories: StoreCategory[]
  onAdd: (item: ExtraItemInput) => void
}

/**
 * Adds a free-text item to a list, in a drawer. It's saved at once, and
 * offline it waits on the phone like every other change.
 */
export function ExtraItemDrawer({
  open,
  onOpenChange,
  list,
  categories,
  onAdd
}: ExtraItemDrawerProps) {
  return (
    <DrawerShell
      open={open}
      onOpenChange={onOpenChange}
      title="Lägg till vara"
      description={`På ${listTitle(list).toLocaleLowerCase('sv')}, ${formatShoppingDay(list.shoppingDay)}.`}
    >
      {open ? (
        <ExtraItemForm
          categories={categories}
          onCancel={() => onOpenChange(false)}
          onSubmit={(item) => {
            onAdd(item)
            onOpenChange(false)
          }}
        />
      ) : null}
    </DrawerShell>
  )
}

export function ExtraItemForm({
  categories,
  onSubmit,
  onCancel
}: {
  categories: StoreCategory[]
  onSubmit: (item: ExtraItemInput) => void
  onCancel: () => void
}) {
  const form = useForm({
    defaultValues: EMPTY,
    onSubmit: ({ value }) => onSubmit(toExtraItem(value, crypto.randomUUID()))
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
              if (value.trim() === '') return 'Skriv vad ni ska köpa.'
              if (value.trim().length > MAX_NAME_LENGTH) {
                return `Högst ${MAX_NAME_LENGTH} tecken.`
              }
              return undefined
            }
          }}
        >
          {(field) => (
            <TextField
              field={field}
              label="Vara"
              required
              placeholder="t.ex. Tandkräm"
              assistiveText="Det som står på listan"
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
                label="Mängd"
                inputMode="decimal"
                placeholder="t.ex. 2"
                assistiveText="Valfritt"
                className="w-36"
              />
            )}
          </form.Field>
          <form.Field name="unit">
            {(field) => (
              <SelectField
                field={field}
                label="Enhet"
                options={BASE_UNITS.map((unit) => ({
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
            <SelectField
              field={field}
              label="Butikskategori"
              assistiveText="Var i butiken, så hamnar den rätt på listan"
              options={[
                {
                  value: '',
                  label: UNCATEGORISED
                },
                ...sortCategories(categories).map((category) => ({
                  value: category.id,
                  label: category.name
                }))
              ]}
            />
          )}
        </form.Field>
      </div>

      <div className="flex shrink-0 justify-end gap-2 border-t p-4">
        <Button
          variant="outline"
          onClick={onCancel}
        >
          Avbryt
        </Button>
        <form.Subscribe selector={(state) => state.canSubmit}>
          {(canSubmit) => (
            <Button
              type="submit"
              disabled={!canSubmit}
            >
              Lägg till
            </Button>
          )}
        </form.Subscribe>
      </div>
    </form>
  )
}
