import { useForm, useStore } from '@tanstack/react-form'
import { PlusIcon, Trash2Icon } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { CheckboxField } from '@/components/form/CheckboxField'
import { Field, fieldError, RequiredMark } from '@/components/form/Field'
import { NumberField } from '@/components/form/NumberField'
import { RadioGroupField } from '@/components/form/RadioGroupField'
import { TextareaField } from '@/components/form/TextareaField'
import { TextField } from '@/components/form/TextField'
import { Button } from '@/components/ui/button'
import type { Ingredient, ProteinFamily } from '@/features/ingredients/api'
import { IngredientDrawer } from '@/features/ingredients/IngredientDrawer'
import { FrozenIcon } from '@/features/ingredients/icons'
import { sameName, unitShort } from '@/features/ingredients/labels'
import {
  familyLabel,
  isSingleEmoji
} from '@/features/ingredients/ProteinFamilyField'
import { LIMITS } from '@/features/settings/settings'
import { cn } from '@/lib/utils'
import {
  type IngredientLineDraft,
  type PreferredSide,
  RECIPE_LIMITS,
  type Recipe,
  type RecipeDraft,
  type RecipeInput
} from './api'
import { IngredientPicker } from './IngredientPicker'
import {
  amountFromMeasured,
  draftAmountText,
  type LineSource,
  lineSource,
  MAX_RECIPE_LINES,
  measuredFromTyped,
  mergeLines,
  scaleFactor,
  servingsNumber
} from './import'
import { duplicateRecipeMessage } from './labels'
import { PasteIngredients } from './PasteIngredients'
import { PLATE_EMOJI, pickMainProtein, proteinIngredients } from './protein'
import { FavouriteIcon, LeftoverIcon } from './RecipeDetails'
import { RecipeEmojiField } from './RecipeEmojiField'
import { SidePicker } from './SidePicker'
import { SpecialTagsField } from './SpecialTagsField'
import { amountText, parseAmount } from './scale'

export const SERVINGS_LIMITS = LIMITS.defaultServings
const MINUTES_LIMITS = LIMITS.cookingMinutes
const MAX_AMOUNT = 100_000

type LineValues = {
  /** Keeps a row's identity while rows are added and removed. */
  key: string
  ingredientId: string
  /** Kept as text while editing, with a decimal comma or point. */
  amount: string
  /** Set on a line read from a page or a paste (#249): a review line. */
  source?: LineSource
}

/** A main is planned as a dinner; a side is served with one. */
type Kind = 'main' | 'side'

const KINDS = [
  'main',
  'side'
] as const satisfies readonly Kind[]

type FormValues = {
  name: string
  kind: Kind
  servings: string
  cookingMinutes: string
  lines: LineValues[]
  instructions: string
  sourceUrl: string
  leftoverFriendly: boolean
  freezable: boolean
  favourite: boolean
  sides: PreferredSide[]
  specialTags: string[]
  /** Only asked for when the lines have several protein ingredients. */
  mainProteinIngredientId: string
  /** One emoji, or '' for the main protein family's. */
  emoji: string
}

let lineCounter = 0
function newLine(
  ingredientId = '',
  amount = '',
  source?: LineSource
): LineValues {
  lineCounter += 1
  return {
    key: `line-${lineCounter}`,
    ingredientId,
    amount,
    source
  }
}

/** A line read by the parser, for review. `basis`: see LineSource. */
function reviewLine(line: IngredientLineDraft, basis: number | null) {
  return newLine(
    line.ingredientId ?? '',
    draftAmountText(line),
    lineSource(line, basis)
  )
}

/** A heading is shown, and removable, but never saved. */
const isHeading = (line: LineValues) => line.source?.heading === true

function toFormValues(
  recipe: Recipe | undefined,
  defaultServings: number,
  draft?: RecipeDraft
): FormValues {
  // A draft's servings and time are left empty when the page gave none, for
  // the user to fill in.
  const servings =
    recipe?.servings ?? (draft ? draft.servings : defaultServings)
  return {
    name: recipe?.name ?? draft?.name ?? '',
    kind: recipe?.isSide ? 'side' : 'main',
    servings: servings?.toString() ?? '',
    cookingMinutes:
      (recipe?.cookingMinutes ?? draft?.cookingMinutes)?.toString() ?? '',
    lines: recipe
      ? recipe.lines.map((line) =>
          newLine(line.ingredientId, amountText(line.amount))
        )
      : draft && draft.lines.length > 0
        ? draft.lines.map((line) => reviewLine(line, draft.pageServings))
        : [
            newLine()
          ],
    instructions: recipe?.instructions ?? draft?.instructions ?? '',
    sourceUrl: recipe?.sourceUrl ?? draft?.sourceUrl ?? '',
    leftoverFriendly: recipe?.leftoverFriendly ?? false,
    freezable: recipe?.freezable ?? false,
    favourite: recipe?.favourite ?? false,
    sides: recipe?.sides ?? [],
    specialTags: recipe?.specialTags ?? [],
    mainProteinIngredientId: recipe?.mainProteinIngredientId ?? '',
    emoji: recipe?.emoji ?? ''
  }
}

/** The protein ingredients among the form's lines. */
function lineProteins(lines: LineValues[], ingredients: Ingredient[]) {
  return proteinIngredients(
    lines.map((line) => line.ingredientId),
    ingredients
  )
}

export function toInput(
  values: FormValues,
  ingredients: Ingredient[] = []
): RecipeInput {
  const instructions = values.instructions.trim()
  const sourceUrl = values.sourceUrl.trim()
  return {
    name: values.name.trim(),
    servings: Number(values.servings.trim()),
    cookingMinutes: Number(values.cookingMinutes.trim()),
    // Headings are dropped, and lines of the same ingredient summed.
    lines: mergeLines(
      values.lines
        .filter((line) => !isHeading(line))
        .map((line) => ({
          ingredientId: line.ingredientId,
          amount: parseAmount(line.amount) ?? 0
        }))
    ),
    instructions: instructions || null,
    sourceUrl: sourceUrl || null,
    leftoverFriendly: values.leftoverFriendly,
    freezable: values.freezable,
    isSide: values.kind === 'side',
    favourite: values.favourite,
    // A side has no sides; any picked before switching are dropped.
    sides: values.kind === 'side' ? [] : values.sides,
    specialTags: values.specialTags,
    mainProteinIngredientId:
      pickMainProtein(
        lineProteins(values.lines, ingredients),
        values.mainProteinIngredientId
      )?.id ?? null,
    emoji: values.emoji || null
  }
}

function wholeNumberError(
  value: string,
  {
    min,
    max
  }: {
    min: number
    max: number
  }
): boolean {
  const number = Number(value.trim())
  return (
    value.trim() === '' ||
    !Number.isInteger(number) ||
    number < min ||
    number > max
  )
}

function isHttpUrl(text: string): boolean {
  try {
    const url = new URL(text)
    return url.protocol === 'http:' || url.protocol === 'https:'
  } catch {
    return false
  }
}

export type RecipeFormProps = {
  /** The recipe to edit. Leave out to add a new one. */
  recipe?: Recipe
  /**
   * A recipe read from a link (#249) to review in a new recipe's form. With
   * no lines, it is the manual form after a failed import, link kept.
   */
  draft?: RecipeDraft
  ingredients: Ingredient[]
  /**
   * Every recipe: those usable as a side are offered as sides, and the
   * picked ones are named from it.
   */
  recipes: Recipe[]
  /** For the proteins' families and the default emoji. */
  families?: ProteinFamily[]
  /** Special tags used on the household's recipes, offered to tap. */
  knownTags?: string[]
  /** Base servings of a new recipe: the household's default. */
  defaultServings: number
  onSubmit: (input: RecipeInput) => Promise<void>
  onCancel: () => void
  /** Why the last save failed, shown above the buttons. */
  saveError?: string
}

/**
 * The quick-add drawer, and where the new ingredient goes: on a line, or
 * as a side.
 */
type QuickAdd = {
  open: boolean
  target?:
    | {
        kind: 'line'
        lineKey: string
      }
    | {
        kind: 'side'
      }
  name?: string
}

/**
 * Every field of a recipe, laid out for a DrawerShell: the fields scroll
 * and the buttons stay at the bottom.
 */
export function RecipeForm({
  recipe,
  draft,
  ingredients,
  recipes,
  families = [],
  knownTags = [],
  defaultServings,
  onSubmit,
  onCancel,
  saveError
}: RecipeFormProps) {
  const { t } = useTranslation()
  // Made once: the form resets whenever its defaults change, and each call
  // makes new line keys.
  const [defaultValues] = useState(() =>
    toFormValues(recipe, defaultServings, draft)
  )
  const form = useForm({
    defaultValues,
    onSubmit: ({ value }) => onSubmit(toInput(value, allIngredients))
  })
  const lines = useStore(form.store, (state) => state.values.lines)
  const mainProteinId = useStore(
    form.store,
    (state) => state.values.mainProteinIngredientId
  )
  const [quickAdd, setQuickAdd] = useState<QuickAdd>({
    open: false
  })
  // Ingredients added here, usable before the ingredient list refetches.
  const [added, setAdded] = useState<Ingredient[]>([])
  const allIngredients = [
    ...ingredients,
    ...added.filter((a) => !ingredients.some((i) => i.id === a.id))
  ]
  const ingredientById = (id: string) =>
    allIngredients.find((ingredient) => ingredient.id === id)
  // The servings typed so far, if they're a number a recipe can hold.
  const typedServings = () =>
    servingsNumber(form.getFieldValue('servings'), SERVINGS_LIMITS)
  // A review line's amount, worked out again from what the parser measured:
  // when its ingredient is picked, and when the servings change (#249).
  // Empty when its unit is another kind than the ingredient's.
  const reviewAmount = (
    line: LineValues | undefined,
    ingredient: Ingredient | undefined,
    servings = typedServings()
  ) =>
    amountFromMeasured(
      line?.source?.measured ?? null,
      ingredient,
      scaleFactor(line?.source?.basis ?? null, servings)
    )
  const pickedIngredient = (
    index: number,
    ingredientId: string,
    ingredient = ingredientById(ingredientId)
  ) => {
    const line = form.getFieldValue('lines')[index]
    // A line with nothing measured keeps what the user typed.
    if (!line?.source?.measured) return
    form.setFieldValue(
      `lines[${index}].amount`,
      reviewAmount(line, ingredient),
      {
        dontRunListeners: true
      }
    )
  }
  // Lines read from a paste are added to the form, replacing the one empty
  // row a new form starts with.
  const addPasted = (pasted: IngredientLineDraft[]) =>
    form.setFieldValue('lines', (current) => {
      const blank =
        current.length === 1 &&
        !current[0].ingredientId &&
        !current[0].amount &&
        !current[0].source
      return [
        ...(blank ? [] : current),
        ...pasted.map((line) => reviewLine(line, null))
      ]
    })
  // A recipe can't be its own side.
  const sideRecipes = recipes.filter(
    (other) => other.isSide && other.id !== recipe?.id
  )
  const kind = useStore(form.store, (state) => state.values.kind)
  const familyById = (id: string | null) =>
    families.find((family) => family.id === id)
  const proteins = lineProteins(lines, allIngredients)
  const mainFamily = familyById(
    pickMainProtein(proteins, mainProteinId)?.proteinFamilyId ?? null
  )

  return (
    <>
      <form
        noValidate
        className="flex min-h-0 flex-1 flex-col"
        onSubmit={(event) => {
          event.preventDefault()
          void form.handleSubmit()
        }}
      >
        <div className="grid flex-1 content-start gap-6 overflow-y-auto p-4">
          {draft ? (
            <p
              role="status"
              className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-amber-900 text-sm dark:text-amber-200"
            >
              {draft.lines.length > 0
                ? t('recipes.import.reviewNotice')
                : t('recipes.import.manualNotice')}
            </p>
          ) : null}

          <form.Field
            name="name"
            validators={{
              onChange: ({ value }) => {
                const name = value.trim()
                if (!name) return t('recipes.form.name.required')
                if (name.length > RECIPE_LIMITS.name)
                  return t('recipes.form.name.tooLong', {
                    max: RECIPE_LIMITS.name
                  })
                // Names are unique in the household, compared like the
                // backend does; keeping the recipe's own name is fine.
                const taken = recipes.some(
                  (other) =>
                    other.id !== recipe?.id && sameName(other.name, name)
                )
                if (taken) return duplicateRecipeMessage(name)
                return undefined
              }
            }}
          >
            {(field) => (
              <TextField
                field={field}
                label={t('recipes.form.name.label')}
                required
                placeholder={t('recipes.form.name.placeholder')}
              />
            )}
          </form.Field>

          <form.Field name="kind">
            {(field) => (
              <RadioGroupField
                field={field}
                label={t('recipes.form.kind.label')}
                required
                columns={2}
                options={KINDS.map((value) => ({
                  value,
                  label: t(`recipes.form.kinds.${value}.label`),
                  description: t(`recipes.form.kinds.${value}.description`)
                }))}
                info={t('recipes.form.kind.info')}
              />
            )}
          </form.Field>

          <div className="grid grid-cols-2 gap-4">
            <form.Field
              name="servings"
              listeners={{
                // Every amount follows the servings (#249).
                onChange: ({ value }) => {
                  const servings = servingsNumber(value, SERVINGS_LIMITS)
                  if (servings === undefined) return
                  form.getFieldValue('lines').forEach((line, index) => {
                    if (!line.source?.measured) return
                    const amount = reviewAmount(
                      line,
                      ingredientById(line.ingredientId),
                      servings
                    )
                    if (amount) {
                      form.setFieldValue(`lines[${index}].amount`, amount, {
                        dontRunListeners: true
                      })
                    }
                  })
                }
              }}
              validators={{
                onChange: ({ value }) =>
                  wholeNumberError(value, SERVINGS_LIMITS)
                    ? t('recipes.form.servings.invalid', {
                        min: SERVINGS_LIMITS.min,
                        max: SERVINGS_LIMITS.max
                      })
                    : undefined
              }}
            >
              {(field) => (
                <NumberField
                  field={field}
                  label={t('recipes.form.servings.label')}
                  required
                  unit={t('recipes.form.servings.unit')}
                  assistiveText={
                    draft && draft.lines.length > 0
                      ? draft.pageServings !== null && draft.servings === null
                        ? t('recipes.import.servingsFromPage', {
                            count: draft.pageServings
                          })
                        : t('recipes.import.servingsScale')
                      : t('recipes.form.servings.assistiveText')
                  }
                />
              )}
            </form.Field>

            <form.Field
              name="cookingMinutes"
              validators={{
                onChange: ({ value }) =>
                  wholeNumberError(value, MINUTES_LIMITS)
                    ? t('recipes.form.cookingMinutes.invalid', {
                        min: MINUTES_LIMITS.min,
                        max: MINUTES_LIMITS.max
                      })
                    : undefined
              }}
            >
              {(field) => (
                <NumberField
                  field={field}
                  label={t('recipes.form.cookingMinutes.label')}
                  required
                  unit={t('recipes.form.cookingMinutes.unit')}
                  placeholder="30"
                  assistiveText={t('recipes.form.cookingMinutes.assistiveText')}
                  info={t('recipes.form.cookingMinutes.info')}
                />
              )}
            </form.Field>
          </div>

          <div className="grid gap-4">
            <form.Field name="favourite">
              {(field) => (
                <CheckboxField
                  field={field}
                  label={t('recipes.form.favourite.label')}
                  icon={<FavouriteIcon />}
                  assistiveText={t('recipes.form.favourite.assistiveText')}
                  info={t('recipes.form.favourite.info')}
                />
              )}
            </form.Field>
            <form.Field name="leftoverFriendly">
              {(field) => (
                <CheckboxField
                  field={field}
                  label={t('recipes.form.leftoverFriendly.label')}
                  icon={<LeftoverIcon />}
                  assistiveText={t(
                    'recipes.form.leftoverFriendly.assistiveText'
                  )}
                  info={t('recipes.form.leftoverFriendly.info')}
                />
              )}
            </form.Field>
            <form.Field name="freezable">
              {(field) => (
                <CheckboxField
                  field={field}
                  label={t('recipes.form.freezable.label')}
                  icon={<FrozenIcon />}
                  assistiveText={t('recipes.form.freezable.assistiveText')}
                  info={t('recipes.form.freezable.info')}
                />
              )}
            </form.Field>
            <form.Field name="specialTags">
              {(field) => (
                <SpecialTagsField
                  field={field}
                  knownTags={knownTags}
                />
              )}
            </form.Field>
          </div>

          <form.Field
            name="lines"
            mode="array"
            validators={{
              onChange: ({ value }) => {
                const real = value.filter((line) => !isHeading(line))
                if (real.length === 0) return t('recipes.form.lines.required')
                // Lines of one ingredient are summed on save, so the limits
                // are checked on what would be saved.
                const merged = mergeLines(
                  real.map((line) => ({
                    ingredientId: line.ingredientId,
                    amount: parseAmount(line.amount) ?? 0
                  }))
                )
                if (merged.length > MAX_RECIPE_LINES) {
                  return t('recipes.form.lines.tooMany', {
                    max: MAX_RECIPE_LINES,
                    count: merged.length - MAX_RECIPE_LINES
                  })
                }
                const tooBig = merged.find((line) => line.amount > MAX_AMOUNT)
                if (tooBig) {
                  return t('recipes.form.lines.sumTooLarge', {
                    name: ingredientById(tooBig.ingredientId)?.name ?? ''
                  })
                }
                return undefined
              }
            }}
          >
            {(linesField) => (
              <fieldset className="grid gap-3">
                <legend className="mb-1 grid gap-1">
                  <span className="font-medium text-sm">
                    {t('recipes.form.lines.legend')}
                    <RequiredMark />
                  </span>
                  <span className="text-muted-foreground text-xs">
                    {t('recipes.form.lines.description')}
                  </span>
                </legend>

                <form.Field
                  name="mainProteinIngredientId"
                  validators={{
                    // Rechecked when the lines change, so the error goes
                    // away once only one protein is left.
                    onChangeListenTo: [
                      'lines'
                    ],
                    onChange: ({ value, fieldApi }) => {
                      const options = lineProteins(
                        fieldApi.form.getFieldValue('lines'),
                        allIngredients
                      )
                      return options.length > 1 &&
                        !options.some((p) => p.id === value)
                        ? t('recipes.form.mainProtein.required')
                        : undefined
                    }
                  }}
                >
                  {(mainField) => (
                    <>
                      {lines.map((line, index) => {
                        if (isHeading(line)) {
                          return (
                            <div
                              key={line.key}
                              className="flex items-center justify-between gap-2 rounded-md border border-dashed bg-muted/40 p-3"
                            >
                              <div className="grid min-w-0 gap-0.5">
                                <span className="break-words font-medium text-sm">
                                  {line.source?.text}
                                </span>
                                <span className="text-muted-foreground text-xs">
                                  {t('recipes.form.line.headingHint')}
                                </span>
                              </div>
                              <Button
                                variant="ghost"
                                size="icon"
                                aria-label={t(
                                  'recipes.form.line.removeHeading',
                                  {
                                    text: line.source?.text
                                  }
                                )}
                                onClick={() =>
                                  void linesField.removeValue(index)
                                }
                              >
                                <Trash2Icon />
                              </Button>
                            </div>
                          )
                        }
                        const ingredient = ingredientById(line.ingredientId)
                        // An imported line the user must give an amount.
                        const flagged =
                          line.source !== undefined && line.amount.trim() === ''
                        const duplicate =
                          line.ingredientId !== '' &&
                          lines.some(
                            (other) =>
                              other.key !== line.key &&
                              !isHeading(other) &&
                              other.ingredientId === line.ingredientId
                          )
                        const unknown = line.ingredientId !== '' && !ingredient
                        const family = ingredient?.isProtein
                          ? familyById(ingredient.proteinFamilyId)
                          : undefined
                        return (
                          <div
                            key={line.key}
                            className={cn(
                              'grid grid-cols-[1fr_7rem_auto] items-start gap-2 rounded-md border p-3',
                              flagged && 'border-amber-500 bg-amber-500/10'
                            )}
                          >
                            <form.Field
                              name={`lines[${index}].ingredientId`}
                              validators={{
                                onChange: ({ value }) =>
                                  value
                                    ? undefined
                                    : t('recipes.form.line.ingredientRequired')
                              }}
                            >
                              {(field) => (
                                <Field
                                  label={t('recipes.form.line.ingredientLabel')}
                                  required
                                  error={
                                    unknown
                                      ? t('recipes.form.line.ingredientGone')
                                      : fieldError(field)
                                  }
                                >
                                  {(control) => (
                                    <IngredientPicker
                                      control={control}
                                      ingredients={allIngredients}
                                      usedIds={lines
                                        .filter(
                                          (other) => other.key !== line.key
                                        )
                                        .map((other) => other.ingredientId)}
                                      value={field.state.value}
                                      onChange={(ingredientId) => {
                                        field.handleChange(ingredientId)
                                        pickedIngredient(index, ingredientId)
                                      }}
                                      onBlur={field.handleBlur}
                                      onAddNew={(name) =>
                                        setQuickAdd({
                                          open: true,
                                          target: {
                                            kind: 'line',
                                            lineKey: line.key
                                          },
                                          name
                                        })
                                      }
                                    />
                                  )}
                                </Field>
                              )}
                            </form.Field>

                            <form.Field
                              name={`lines[${index}].amount`}
                              listeners={{
                                // A typed amount replaces what was measured,
                                // and still follows the servings.
                                onChange: ({ value }) => {
                                  const current =
                                    form.getFieldValue('lines')[index]
                                  if (!current?.source) return
                                  const amount = parseAmount(value)
                                  const picked = ingredientById(
                                    current.ingredientId
                                  )
                                  let measured = current.source.measured
                                  if (value.trim() === '') measured = null
                                  else if (picked && amount && amount > 0) {
                                    measured = measuredFromTyped(
                                      amount,
                                      picked.baseUnit,
                                      scaleFactor(
                                        current.source.basis,
                                        typedServings()
                                      )
                                    )
                                  }
                                  form.setFieldValue(
                                    `lines[${index}].source`,
                                    {
                                      ...current.source,
                                      measured
                                    },
                                    {
                                      dontRunListeners: true,
                                      dontValidate: true
                                    }
                                  )
                                }
                              }}
                              validators={{
                                onChange: ({ value }) => {
                                  const amount = parseAmount(value)
                                  if (
                                    amount === undefined ||
                                    amount <= 0 ||
                                    amount > MAX_AMOUNT
                                  ) {
                                    return t('recipes.form.line.amountInvalid')
                                  }
                                  return undefined
                                }
                              }}
                            >
                              {(field) => (
                                <NumberField
                                  field={field}
                                  label={t('recipes.form.line.amountLabel')}
                                  required
                                  inputMode="decimal"
                                  unit={
                                    ingredient
                                      ? unitShort(ingredient.baseUnit)
                                      : undefined
                                  }
                                />
                              )}
                            </form.Field>

                            <Button
                              variant="ghost"
                              size="icon"
                              className="mt-6"
                              aria-label={
                                ingredient
                                  ? t('recipes.form.line.remove', {
                                      name: ingredient.name
                                    })
                                  : t('recipes.form.line.removeUnnamed')
                              }
                              onClick={() => void linesField.removeValue(index)}
                            >
                              <Trash2Icon />
                            </Button>

                            {ingredient?.isProtein ? (
                              <div className="col-span-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
                                <span className="text-muted-foreground">
                                  {family
                                    ? t('recipes.form.line.proteinWithFamily', {
                                        family: familyLabel(family)
                                      })
                                    : t('recipes.form.line.protein')}
                                </span>
                                {proteins.length > 1 ? (
                                  <label className="flex cursor-pointer items-center gap-2">
                                    <input
                                      type="radio"
                                      name={mainField.name}
                                      value={ingredient.id}
                                      checked={
                                        mainField.state.value === ingredient.id
                                      }
                                      aria-invalid={
                                        fieldError(mainField) ? true : undefined
                                      }
                                      onBlur={mainField.handleBlur}
                                      onChange={() =>
                                        mainField.handleChange(ingredient.id)
                                      }
                                      className="cursor-pointer accent-primary"
                                    />
                                    {t('recipes.form.mainProtein.label')}
                                    <span className="sr-only">
                                      {t('recipes.form.mainProtein.labelName', {
                                        name: ingredient.name
                                      })}
                                    </span>
                                  </label>
                                ) : null}
                              </div>
                            ) : null}

                            {line.source ? (
                              <div className="col-span-3 grid gap-1.5 text-xs">
                                <p className="break-words text-muted-foreground">
                                  {t('recipes.form.line.fromRecipe', {
                                    text: line.source.text
                                  })}
                                </p>
                                {flagged ? (
                                  <p className="text-amber-900 dark:text-amber-200">
                                    {t('recipes.form.line.flagged')}
                                  </p>
                                ) : null}
                                {duplicate ? (
                                  <p className="text-muted-foreground">
                                    {t('recipes.form.line.duplicate')}
                                  </p>
                                ) : null}
                                {!line.ingredientId && line.source.name ? (
                                  <Button
                                    variant="outline"
                                    size="sm"
                                    className="justify-self-start"
                                    onClick={() =>
                                      setQuickAdd({
                                        open: true,
                                        target: {
                                          kind: 'line',
                                          lineKey: line.key
                                        },
                                        name: line.source?.name ?? undefined
                                      })
                                    }
                                  >
                                    <PlusIcon />
                                    {t('recipes.newIngredientOption.named', {
                                      name: line.source.name
                                    })}
                                  </Button>
                                ) : null}
                              </div>
                            ) : null}
                          </div>
                        )
                      })}

                      {fieldError(mainField) ? (
                        <p
                          role="alert"
                          className="text-destructive text-xs"
                        >
                          {fieldError(mainField)}
                        </p>
                      ) : proteins.length > 1 ? (
                        <p className="text-muted-foreground text-xs">
                          {t('recipes.form.mainProtein.hint')}
                        </p>
                      ) : null}
                    </>
                  )}
                </form.Field>

                {fieldError(linesField) ? (
                  <p
                    role="alert"
                    className="text-destructive text-xs"
                  >
                    {fieldError(linesField)}
                  </p>
                ) : null}

                <div className="flex flex-wrap items-start gap-2">
                  <Button
                    variant="outline"
                    onClick={() => linesField.pushValue(newLine())}
                  >
                    <PlusIcon />
                    {t('recipes.form.lines.add')}
                  </Button>
                  <PasteIngredients onLines={addPasted} />
                </div>
              </fieldset>
            )}
          </form.Field>

          {kind === 'main' ? (
            <form.Field name="sides">
              {(field) => (
                <Field
                  label={t('recipes.form.sides.label')}
                  assistiveText={t('recipes.form.sides.assistiveText')}
                  info={t('recipes.form.sides.info')}
                >
                  {(control) => (
                    <SidePicker
                      control={control}
                      ingredients={allIngredients}
                      recipes={recipes}
                      sideRecipes={sideRecipes}
                      value={field.state.value}
                      onChange={field.handleChange}
                      onBlur={field.handleBlur}
                      onAddNew={(name) =>
                        setQuickAdd({
                          open: true,
                          target: {
                            kind: 'side'
                          },
                          name
                        })
                      }
                    />
                  )}
                </Field>
              )}
            </form.Field>
          ) : null}

          <form.Field
            name="emoji"
            validators={{
              onChange: ({ value }) =>
                value && !isSingleEmoji(value)
                  ? t('recipes.form.emoji.invalid')
                  : undefined
            }}
          >
            {(field) => (
              <RecipeEmojiField
                field={field}
                defaultEmoji={mainFamily?.emoji ?? PLATE_EMOJI}
                defaultLabel={
                  mainFamily?.name ?? t('recipes.form.emoji.noProtein')
                }
              />
            )}
          </form.Field>

          <form.Field
            name="instructions"
            validators={{
              onChange: ({ value }) =>
                value.trim().length > RECIPE_LIMITS.instructions
                  ? t('recipes.form.instructions.tooLong')
                  : undefined
            }}
          >
            {(field) => (
              <TextareaField
                field={field}
                label={t('recipes.form.instructions.label')}
                placeholder={t('recipes.form.instructions.placeholder')}
                rows={6}
              />
            )}
          </form.Field>

          <form.Field
            name="sourceUrl"
            validators={{
              onChange: ({ value }) => {
                const url = value.trim()
                if (url.length > RECIPE_LIMITS.sourceUrl)
                  return t('recipes.form.sourceUrl.tooLong', {
                    max: RECIPE_LIMITS.sourceUrl
                  })
                return url && !isHttpUrl(url)
                  ? t('recipes.form.sourceUrl.invalid')
                  : undefined
              }
            }}
          >
            {(field) => (
              <TextField
                field={field}
                label={t('recipes.form.sourceUrl.label')}
                placeholder={t('recipes.form.sourceUrl.placeholder')}
                autoComplete="url"
                assistiveText={t('recipes.form.sourceUrl.assistiveText')}
              />
            )}
          </form.Field>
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

      {/* Outside the form: React events bubble out of portals, so the quick-add
        form's submit would otherwise submit the recipe too. */}
      <IngredientDrawer
        open={quickAdd.open}
        initialName={quickAdd.name}
        onOpenChange={(open) =>
          setQuickAdd((current) => ({
            ...current,
            open
          }))
        }
        onSaved={(ingredient) => {
          setAdded((list) => [
            ...list,
            ingredient
          ])
          const target = quickAdd.target
          if (target?.kind === 'side') {
            form.setFieldValue('sides', (sides) => [
              ...sides,
              {
                kind: 'ingredient',
                ingredientId: ingredient.id
              }
            ])
            return
          }
          const index = form
            .getFieldValue('lines')
            .findIndex((line) => line.key === target?.lineKey)
          if (index !== -1) {
            form.setFieldValue(`lines[${index}].ingredientId`, ingredient.id)
            pickedIngredient(index, ingredient.id, ingredient)
          }
        }}
      />
    </>
  )
}
