import { type AnyFieldApi, useForm, useStore } from '@tanstack/react-form'
import { PlusIcon } from 'lucide-react'
import { useId, useState } from 'react'
import { isConflict } from '@/api/problem'
import { CheckboxField } from '@/components/form/CheckboxField'
import { Field, fieldError } from '@/components/form/Field'
import { NumberField } from '@/components/form/NumberField'
import { RadioGroupField } from '@/components/form/RadioGroupField'
import { TextField } from '@/components/form/TextField'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import type {
  BaseUnit,
  FreezerMode,
  Ingredient,
  IngredientInput,
  ProteinFamily,
  ProteinFamilyInput,
  StoreCategory
} from './api'
import { FreshIcon, FrozenIcon, ProteinIcon, ThawIcon } from './icons'
import {
  BASE_UNITS,
  duplicateCategoryMessage,
  duplicateIngredientMessage,
  FREEZER_MODES,
  frozenLockedMessage,
  type IngredientUsage,
  sameName,
  sortCategories,
  unitLockedMessage
} from './labels'
import { ProteinFamilyField } from './ProteinFamilyField'

export const MAX_THAW_DAYS = 7

/** How a freezable ingredient is thawed, as picked in the form. */
type ThawMode = 'none' | 'sameDay' | 'daysAhead'

const THAW_OPTIONS: {
  value: ThawMode
  label: string
  description: string
}[] = [
  {
    value: 'daysAhead',
    label: 'Dagar innan',
    description: 'Påminnelse några dagar innan den lagas'
  },
  {
    value: 'sameDay',
    label: 'Samma dag',
    description: 'Påminnelse på morgonen samma dag'
  },
  {
    value: 'none',
    label: 'Behöver inte tinas',
    description: 'Kan tas direkt ur frysen, t.ex. ärtor'
  }
]

function thawMode(days: number | null | undefined): ThawMode {
  if (days === null) return 'none'
  if (days === 0) return 'sameDay'
  return 'daysAhead'
}

const UNIT_OPTIONS = BASE_UNITS.map((unit) => ({
  value: unit.value,
  label: `${unit.label} (${unit.short})`
}))

type FormValues = {
  name: string
  storeCategoryId: string
  baseUnit: BaseUnit
  fresh: boolean
  canBeFrozen: boolean
  freezerMode: FreezerMode
  thawMode: ThawMode
  /** Days ahead when `thawMode` is daysAhead, kept as text while editing. */
  thawDays: string
  isProtein: boolean
  /** The picked family's id, or '' while none is picked. */
  proteinFamilyId: string
}

function toFormValues(
  ingredient: Ingredient | undefined,
  initialName: string
): FormValues {
  return {
    name: ingredient?.name ?? initialName,
    storeCategoryId: ingredient?.storeCategoryId ?? '',
    baseUnit: ingredient?.baseUnit ?? 'g',
    fresh: ingredient?.fresh ?? false,
    canBeFrozen: ingredient?.canBeFrozen ?? false,
    freezerMode: ingredient?.freezerMode ?? 'wholePack',
    // A new freezable ingredient defaults to thawing 1 day ahead.
    thawMode: thawMode(ingredient?.canBeFrozen ? ingredient.thawDaysAhead : 1),
    thawDays:
      ingredient?.thawDaysAhead && ingredient.thawDaysAhead > 0
        ? ingredient.thawDaysAhead.toString()
        : '1',
    isProtein: ingredient?.isProtein ?? false,
    proteinFamilyId: ingredient?.proteinFamilyId ?? ''
  }
}

/**
 * Freezer mode and thaw days only apply to freezable ingredients, and the
 * family only to proteins.
 */
export function toInput(values: FormValues): IngredientInput {
  const thawDaysAhead = {
    none: null,
    sameDay: 0,
    daysAhead: Number(values.thawDays.trim())
  }[values.thawMode]
  return {
    name: values.name.trim(),
    storeCategoryId: values.storeCategoryId,
    baseUnit: values.baseUnit,
    fresh: values.fresh,
    canBeFrozen: values.canBeFrozen,
    freezerMode: values.canBeFrozen ? values.freezerMode : null,
    thawDaysAhead: values.canBeFrozen ? thawDaysAhead : null,
    isProtein: values.isProtein,
    proteinFamilyId: values.isProtein ? values.proteinFamilyId : null
  }
}

export type IngredientFormProps = {
  /** The ingredient to edit. Leave out to add a new one. */
  ingredient?: Ingredient
  /** Prefills the name of a new ingredient, e.g. from a recipe line. */
  initialName?: string
  categories: StoreCategory[]
  /** Every ingredient's name, to catch duplicates before saving. */
  existingNames: string[]
  onSubmit: (input: IngredientInput) => Promise<void>
  onCancel: () => void
  /** Adds a store category and resolves with it. */
  onCreateCategory: (name: string) => Promise<StoreCategory>
  families: ProteinFamily[]
  /** Creates a protein family, or updates it when an id is given. */
  onSaveFamily: (
    input: ProteinFamilyInput,
    id?: string
  ) => Promise<ProteinFamily>
  /** Why the last save failed, shown above the buttons. */
  saveError?: string
  /**
   * What uses the ingredient being edited, to say before saving that its base
   * unit can't change or it can't stop being freezable. Leave out when it
   * isn't known; the save's 409 says it then.
   */
  usage?: IngredientUsage
}

/**
 * Every field of an ingredient, laid out for a DrawerShell: the fields
 * scroll and the buttons stay at the bottom. #49 reuses it for quick-adding
 * an ingredient from a recipe.
 */
export function IngredientForm({
  ingredient,
  initialName = '',
  categories,
  existingNames,
  onSubmit,
  onCancel,
  onCreateCategory,
  families,
  onSaveFamily,
  saveError,
  usage
}: IngredientFormProps) {
  const form = useForm({
    defaultValues: toFormValues(ingredient, initialName),
    onSubmit: ({ value }) => onSubmit(toInput(value))
  })
  const canBeFrozen = useStore(form.store, (state) => state.values.canBeFrozen)
  const thawModeValue = useStore(form.store, (state) => state.values.thawMode)
  const isProtein = useStore(form.store, (state) => state.values.isProtein)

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
              const name = value.trim()
              if (!name) return 'Fyll i ett namn.'
              if (name.length > 100)
                return 'Korta namnet till högst 100 tecken.'
              const taken = existingNames.some(
                (other) =>
                  sameName(other, name) &&
                  !(ingredient && sameName(ingredient.name, name))
              )
              if (taken) {
                return duplicateIngredientMessage(name)
              }
              return undefined
            }
          }}
        >
          {(field) => (
            <TextField
              field={field}
              label="Namn"
              required
              placeholder="t.ex. Bacon"
            />
          )}
        </form.Field>

        <form.Field
          name="storeCategoryId"
          validators={{
            onChange: ({ value }) => (value ? undefined : 'Välj en kategori.')
          }}
        >
          {(field) => (
            <CategoryField
              field={field}
              categories={categories}
              onCreateCategory={onCreateCategory}
            />
          )}
        </form.Field>

        <form.Field
          name="baseUnit"
          validators={{
            onChange: ({ value }) =>
              ingredient && usage && value !== ingredient.baseUnit
                ? unitLockedMessage(ingredient, usage)
                : undefined
          }}
        >
          {(field) => (
            <RadioGroupField
              field={field}
              label="Grundenhet"
              required
              columns={3}
              options={UNIT_OPTIONS}
              info="Mängder i recept, frysen och inköpslistan anges i den här enheten."
            />
          )}
        </form.Field>

        <form.Field
          name="isProtein"
          listeners={{
            onChange: ({ value }) => {
              // Unticking clears the family.
              if (!value) form.setFieldValue('proteinFamilyId', '')
            }
          }}
        >
          {(field) => (
            <CheckboxField
              field={field}
              label="Protein"
              icon={<ProteinIcon />}
              assistiveText="Kött, fisk eller annat som rätten byggs kring"
              info="Planeringen undviker samma protein, och samma proteinfamilj, för tätt inpå varandra. Hur tätt ställer ni in under Inställningar."
            />
          )}
        </form.Field>

        {isProtein ? (
          <div className="grid gap-6 rounded-md border border-rose-500/25 bg-rose-500/5 p-4">
            <form.Field
              name="proteinFamilyId"
              validators={{
                onChangeListenTo: [
                  'isProtein'
                ],
                onChange: ({ value, fieldApi }) =>
                  fieldApi.form.getFieldValue('isProtein') && !value
                    ? 'Välj en familj, eller lägg till en ny.'
                    : undefined
              }}
            >
              {(field) => (
                <ProteinFamilyField
                  field={field}
                  families={families}
                  onSaveFamily={onSaveFamily}
                />
              )}
            </form.Field>
          </div>
        ) : null}

        <form.Field name="fresh">
          {(field) => (
            <CheckboxField
              field={field}
              label="Färskvara"
              icon={<FreshIcon />}
              assistiveText="Kort hållbarhet, handlas nära dagen den lagas"
              info="Planeringen lägger rätter med färskvaror tidigt efter en handling."
            />
          )}
        </form.Field>

        <form.Field
          name="canBeFrozen"
          validators={{
            onChange: ({ value }) =>
              ingredient?.canBeFrozen && usage && !value
                ? frozenLockedMessage(ingredient, usage.packs)
                : undefined
          }}
          listeners={{
            onChange: ({ value }) => {
              // Unticking clears the freezer details.
              if (!value) {
                form.setFieldValue('freezerMode', 'wholePack')
                form.setFieldValue('thawMode', 'daysAhead')
                form.setFieldValue('thawDays', '1')
              }
            }
          }}
        >
          {(field) => (
            <CheckboxField
              field={field}
              label="Kan frysas"
              icon={<FrozenIcon />}
              assistiveText="Kan ligga i frysen och planeras därifrån"
            />
          )}
        </form.Field>

        {canBeFrozen ? (
          <div className="grid gap-6 rounded-md border border-sky-500/25 bg-sky-500/5 p-4">
            <form.Field name="freezerMode">
              {(field) => (
                <RadioGroupField
                  field={field}
                  label="Frysläge"
                  required
                  options={FREEZER_MODES}
                />
              )}
            </form.Field>

            <div className="grid gap-3">
              <form.Field name="thawMode">
                {(field) => (
                  <RadioGroupField
                    field={field}
                    label="Tina i förväg"
                    icon={<ThawIcon />}
                    required
                    options={THAW_OPTIONS}
                    info="Appen påminner er om att ta fram den ur frysen."
                  />
                )}
              </form.Field>

              {thawModeValue === 'daysAhead' ? (
                <form.Field
                  name="thawDays"
                  validators={{
                    onChange: ({ value }) => {
                      const days = Number(value.trim())
                      if (
                        value.trim() === '' ||
                        !Number.isInteger(days) ||
                        days < 1 ||
                        days > MAX_THAW_DAYS
                      ) {
                        return `Ange ett heltal mellan 1 och ${MAX_THAW_DAYS}.`
                      }
                      return undefined
                    }
                  }}
                >
                  {(field) => (
                    <NumberField
                      field={field}
                      label="Antal dagar innan"
                      required
                      unit="dagar"
                      assistiveText={`1–${MAX_THAW_DAYS} dagar`}
                      className="max-w-48"
                    />
                  )}
                </form.Field>
              ) : null}
            </div>
          </div>
        ) : null}
      </div>

      <div className="grid shrink-0 gap-3 border-t p-4">
        {saveError ? (
          <p
            role="alert"
            className="text-destructive text-sm"
          >
            {saveError}
          </p>
        ) : null}
        <form.Subscribe
          selector={(state) => [
            state.canSubmit,
            state.isSubmitting
          ]}
        >
          {([canSubmit, isSubmitting]) => (
            <div className="flex justify-end gap-2">
              <Button
                variant="outline"
                onClick={onCancel}
              >
                Avbryt
              </Button>
              <Button
                type="submit"
                disabled={!canSubmit || isSubmitting}
              >
                {isSubmitting ? 'Sparar…' : 'Spara'}
              </Button>
            </div>
          )}
        </form.Subscribe>
      </div>
    </form>
  )
}

type CategoryFieldProps = {
  /** A TanStack Form field whose value is a store category id. */
  field: AnyFieldApi
  categories: StoreCategory[]
  onCreateCategory: (name: string) => Promise<StoreCategory>
}

/** Picks a store category, or adds a new one inline and selects it. */
function CategoryField({
  field,
  categories,
  onCreateCategory
}: CategoryFieldProps) {
  const newId = useId()
  // Categories added here, shown even before the parent's list refetches.
  const [added, setAdded] = useState<StoreCategory[]>([])
  const options = sortCategories([
    ...categories,
    ...added.filter((a) => !categories.some((c) => c.id === a.id))
  ])
  const [adding, setAdding] = useState(categories.length === 0)
  const [name, setName] = useState('')
  const [pending, setPending] = useState(false)
  const [addError, setAddError] = useState<string>()

  const select = (id: string) => {
    field.handleChange(id)
    setAdding(false)
    setName('')
    setAddError(undefined)
  }

  const add = async () => {
    const trimmed = name.trim()
    if (!trimmed) {
      setAddError('Fyll i ett namn på kategorin.')
      return
    }
    const existing = options.find((c) => sameName(c.name, trimmed))
    if (existing) {
      // Already there: just pick it.
      select(existing.id)
      return
    }
    setPending(true)
    setAddError(undefined)
    try {
      const category = await onCreateCategory(trimmed)
      setAdded((list) => [
        ...list,
        category
      ])
      select(category.id)
    } catch (error) {
      setAddError(
        isConflict(error)
          ? duplicateCategoryMessage(trimmed)
          : 'Det gick inte att lägga till kategorin. Försök igen.'
      )
    } finally {
      setPending(false)
    }
  }

  return (
    <div className="grid gap-3">
      <Field
        label="Butikskategori"
        required
        assistiveText="Var i butiken den finns"
        info="Inköpslistan grupperas efter butikskategori."
        error={fieldError(field)}
      >
        {(control) => (
          <div className="flex gap-2">
            <select
              {...control}
              name={field.name}
              className="h-9 w-full min-w-0 cursor-pointer rounded-md border border-input bg-transparent px-3 text-base shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-invalid:border-destructive md:text-sm dark:bg-input/30"
              value={field.state.value}
              onBlur={field.handleBlur}
              onChange={(event) => field.handleChange(event.target.value)}
            >
              <option
                value=""
                disabled
              >
                Välj kategori
              </option>
              {options.map((category) => (
                <option
                  key={category.id}
                  value={category.id}
                >
                  {category.name}
                </option>
              ))}
            </select>
            {adding ? null : (
              <Button
                variant="outline"
                onClick={() => setAdding(true)}
              >
                <PlusIcon />
                Ny kategori
              </Button>
            )}
          </div>
        )}
      </Field>

      {adding ? (
        <div className="grid gap-1.5 rounded-md border border-dashed p-3">
          <label
            htmlFor={newId}
            className="font-medium text-sm"
          >
            Ny kategori
          </label>
          <div className="flex gap-2">
            <Input
              id={newId}
              autoComplete="off"
              placeholder="t.ex. Chark"
              value={name}
              onChange={(event) => {
                setName(event.target.value)
                setAddError(undefined)
              }}
              onKeyDown={(event) => {
                // Enter adds the category instead of submitting the form.
                if (event.key === 'Enter') {
                  event.preventDefault()
                  void add()
                }
              }}
              aria-invalid={addError ? true : undefined}
              aria-describedby={addError ? `${newId}-error` : undefined}
            />
            <Button
              variant="outline"
              disabled={pending}
              onClick={() => void add()}
            >
              {pending ? 'Lägger till…' : 'Lägg till'}
            </Button>
            {options.length > 0 ? (
              <Button
                variant="ghost"
                onClick={() => {
                  setAdding(false)
                  setName('')
                  setAddError(undefined)
                }}
              >
                Avbryt
              </Button>
            ) : null}
          </div>
          {addError ? (
            <p
              id={`${newId}-error`}
              role="alert"
              className="text-destructive text-xs"
            >
              {addError}
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}
