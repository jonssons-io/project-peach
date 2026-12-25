import { type AnyFieldApi, useForm, useStore } from '@tanstack/react-form'
import { PlusIcon } from 'lucide-react'
import { type ReactNode, useId, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { offlineSaveMessage } from '@/api/offline'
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
  baseUnits,
  duplicateCategoryMessage,
  duplicateIngredientMessage,
  freezerModes,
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

const THAW_MODES: ThawMode[] = [
  'daysAhead',
  'sameDay',
  'none'
]

function thawMode(days: number | null | undefined): ThawMode {
  if (days === null) return 'none'
  if (days === 0) return 'sameDay'
  return 'daysAhead'
}

/**
 * Perishable, freezable or neither, never both (decided 13 December 2026).
 * The API keeps two flags, `fresh` and `canBeFrozen`; the form has one choice.
 */
type ShelfLife = 'neither' | 'fresh' | 'frozen'

/**
 * An ingredient saved with both flags, before the backend's migration, opens
 * as freezable: that is the flag such ingredients keep.
 */
function shelfLife(ingredient: Ingredient | undefined): ShelfLife {
  if (ingredient?.canBeFrozen) return 'frozen'
  return ingredient?.fresh ? 'fresh' : 'neither'
}

type FormValues = {
  name: string
  storeCategoryId: string
  baseUnit: BaseUnit
  shelfLife: ShelfLife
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
    shelfLife: shelfLife(ingredient),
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
  const canBeFrozen = values.shelfLife === 'frozen'
  return {
    name: values.name.trim(),
    storeCategoryId: values.storeCategoryId,
    baseUnit: values.baseUnit,
    fresh: values.shelfLife === 'fresh',
    canBeFrozen,
    freezerMode: canBeFrozen ? values.freezerMode : null,
    thawDaysAhead: canBeFrozen ? thawDaysAhead : null,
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
  const { t } = useTranslation()
  const form = useForm({
    defaultValues: toFormValues(ingredient, initialName),
    onSubmit: ({ value }) => onSubmit(toInput(value))
  })
  const canBeFrozen = useStore(
    form.store,
    (state) => state.values.shelfLife === 'frozen'
  )
  const thawModeValue = useStore(form.store, (state) => state.values.thawMode)
  const isProtein = useStore(form.store, (state) => state.values.isProtein)
  const unitOptions = baseUnits().map((unit) => ({
    value: unit.value,
    label: `${unit.label} (${unit.short})`
  }))
  const thawOptions = THAW_MODES.map((value) => ({
    value,
    label: t(`ingredients.form.thawMode.options.${value}.label`),
    description: t(`ingredients.form.thawMode.options.${value}.description`)
  }))
  const shelfLifeOptions: {
    value: ShelfLife
    label: string
    icon?: ReactNode
    description?: string
  }[] = [
    {
      value: 'neither',
      label: t('ingredients.form.shelfLife.options.neither.label'),
      description: t('ingredients.form.shelfLife.options.neither.description')
    },
    {
      value: 'fresh',
      label: t('ingredients.form.shelfLife.options.fresh.label'),
      icon: <FreshIcon />,
      description: t('ingredients.form.shelfLife.options.fresh.description')
    },
    {
      value: 'frozen',
      label: t('ingredients.form.shelfLife.options.frozen.label'),
      icon: <FrozenIcon />,
      description: t('ingredients.form.shelfLife.options.frozen.description')
    }
  ]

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
              if (!name) return t('ingredients.form.name.required')
              if (name.length > 100) return t('ingredients.form.name.tooLong')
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
              label={t('ingredients.form.name.label')}
              required
              placeholder={t('ingredients.form.name.placeholder')}
            />
          )}
        </form.Field>

        <form.Field
          name="storeCategoryId"
          validators={{
            onChange: ({ value }) =>
              value ? undefined : t('ingredients.form.category.required')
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
              label={t('ingredients.form.baseUnit.label')}
              required
              columns={3}
              options={unitOptions}
              info={t('ingredients.form.baseUnit.info')}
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
              label={t('ingredients.form.protein.label')}
              icon={<ProteinIcon />}
              assistiveText={t('ingredients.form.protein.assistiveText')}
              info={t('ingredients.form.protein.info')}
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
                    ? t('ingredients.form.protein.familyRequired')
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

        <form.Field
          name="shelfLife"
          validators={{
            onChange: ({ value }) =>
              ingredient?.canBeFrozen && usage && value !== 'frozen'
                ? frozenLockedMessage(ingredient, usage.packs)
                : undefined
          }}
          listeners={{
            onChange: ({ value }) => {
              // Moving away from freezable clears the freezer details.
              if (value !== 'frozen') {
                form.setFieldValue('freezerMode', 'wholePack')
                form.setFieldValue('thawMode', 'daysAhead')
                form.setFieldValue('thawDays', '1')
              }
            }
          }}
        >
          {(field) => (
            <RadioGroupField
              field={field}
              label={t('ingredients.form.shelfLife.label')}
              required
              options={shelfLifeOptions}
              info={t('ingredients.form.shelfLife.info')}
            />
          )}
        </form.Field>

        {canBeFrozen ? (
          <div className="grid gap-6 rounded-md border border-sky-500/25 bg-sky-500/5 p-4">
            <form.Field name="freezerMode">
              {(field) => (
                <RadioGroupField
                  field={field}
                  label={t('ingredients.form.freezerMode.label')}
                  required
                  options={freezerModes()}
                />
              )}
            </form.Field>

            <div className="grid gap-3">
              <form.Field name="thawMode">
                {(field) => (
                  <RadioGroupField
                    field={field}
                    label={t('ingredients.form.thawMode.label')}
                    icon={<ThawIcon />}
                    required
                    options={thawOptions}
                    info={t('ingredients.form.thawMode.info')}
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
                        return t('ingredients.form.thawDays.invalid', {
                          max: MAX_THAW_DAYS
                        })
                      }
                      return undefined
                    }
                  }}
                >
                  {(field) => (
                    <NumberField
                      field={field}
                      label={t('ingredients.form.thawDays.label')}
                      required
                      unit={t('ingredients.form.thawDays.unit')}
                      assistiveText={t(
                        'ingredients.form.thawDays.assistiveText',
                        {
                          max: MAX_THAW_DAYS
                        }
                      )}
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
                {t('common.cancel')}
              </Button>
              <Button
                type="submit"
                disabled={!canSubmit || isSubmitting}
              >
                {isSubmitting ? t('common.saving') : t('common.save')}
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
  const { t } = useTranslation()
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
      setAddError(t('ingredients.form.category.newNameRequired'))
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
          : (offlineSaveMessage(error) ??
              t('ingredients.form.category.addFailed'))
      )
    } finally {
      setPending(false)
    }
  }

  return (
    <div className="grid gap-3">
      <Field
        label={t('ingredients.form.category.label')}
        required
        assistiveText={t('ingredients.form.category.assistiveText')}
        info={t('ingredients.form.category.info')}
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
                {t('ingredients.form.category.placeholder')}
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
                {t('ingredients.form.category.new')}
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
            {t('ingredients.form.category.new')}
          </label>
          <div className="flex gap-2">
            <Input
              id={newId}
              autoComplete="off"
              placeholder={t('ingredients.form.category.newPlaceholder')}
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
              {pending
                ? t('ingredients.form.category.adding')
                : t('common.add')}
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
                {t('common.cancel')}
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
