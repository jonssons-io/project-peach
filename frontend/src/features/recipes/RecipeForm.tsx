import { useForm, useStore } from '@tanstack/react-form'
import {
  ArrowLeftIcon,
  ArrowRightIcon,
  PlusIcon,
  Trash2Icon
} from 'lucide-react'
import { type ReactNode, useEffect, useId, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Field, fieldError, RequiredMark } from '@/components/form/Field'
import { NumberField } from '@/components/form/NumberField'
import { RadioGroupField } from '@/components/form/RadioGroupField'
import { TextareaField } from '@/components/form/TextareaField'
import { TextField } from '@/components/form/TextField'
import { YesNoField } from '@/components/form/YesNoField'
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
  type RecipeInput,
  type SideRef,
  sideKey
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
import { cookingTime, duplicateRecipeMessage } from './labels'
import { PasteIngredients } from './PasteIngredients'
import { PLATE_EMOJI, pickMainProtein, proteinIngredients } from './protein'
import { FavouriteIcon, LeftoverIcon, MainSideIcon } from './RecipeDetails'
import { RecipeEmojiField } from './RecipeEmojiField'
import { RecipeSummary, type SummaryRow } from './RecipeSummary'
import { SidePicker, sideName } from './SidePicker'
import { SpecialTagsField } from './SpecialTagsField'
import { StepNav } from './StepNav'
import { amountText, parseAmount } from './scale'
import { sideRef, sidesWithoutAmount } from './sides'
import { RECIPE_STEPS, type RecipeStep, stepProblems } from './steps'

export const SERVINGS_LIMITS = LIMITS.defaultServings
/** As the settings' limits, but a recipe can also need no cooking (#342). */
const MINUTES_LIMITS = {
  ...LIMITS.cookingMinutes,
  min: 0
}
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

/** A side of the recipe, in one of the form's two lists (#338). */
type SideValues = {
  side: SideRef
  always: boolean
  /** A side recipe's servings, or an ingredient's amount, as text. */
  quantity: string
  /** A side recipe's servings are the main's until changed by hand. */
  followsMain: boolean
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
  sides: SideValues[]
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
    sides: (recipe?.sides ?? []).map((side) => ({
      side: sideRef(side),
      always: side.always,
      quantity:
        side.kind === 'recipe'
          ? (side.servings ?? servings ?? '').toString()
          : side.amount === null
            ? ''
            : amountText(side.amount),
      followsMain: side.kind === 'recipe' && side.servings === null
    })),
    specialTags: recipe?.specialTags ?? [],
    mainProteinIngredientId: recipe?.mainProteinIngredientId ?? '',
    emoji: recipe?.emoji ?? ''
  }
}

function toSide({
  side,
  always,
  quantity,
  followsMain
}: SideValues): PreferredSide {
  return side.kind === 'recipe'
    ? {
        ...side,
        always,
        servings: followsMain ? null : Number(quantity.trim())
      }
    : {
        ...side,
        always,
        amount: parseAmount(quantity) ?? null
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
    sides: values.kind === 'side' ? [] : values.sides.map(toSide),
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
  /**
   * What the heart was pressed to, when the recipe can't be saved until its
   * sides have amounts (#387). The form then opens on those, says why, and
   * saves the heart with the rest.
   */
  pendingFavourite?: boolean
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
  /** Called with the name as it's typed, to show it outside the form. */
  onNameChange?: (name: string) => void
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
        always: boolean
      }
  name?: string
}

/** Where the focus goes when a step opens. */
type StepFocus = 'stay' | 'heading' | 'problem' | 'emptyAmount'

/** A row in the lists of ingredients and sides: name, amount, remove. */
const ROW_CLASS =
  'relative grid grid-cols-[minmax(0,1fr)_7rem_auto] items-center gap-x-2 gap-y-1 py-1'

/**
 * An ingredient's row in a narrow pane: the search field has the full width,
 * with the amount and the remove button under it.
 */
const NARROW_LINE_CLASS =
  '@max-md:grid-cols-[8rem_minmax(0,1fr)_auto] @max-md:gap-y-2 @max-md:border-b @max-md:py-3 @max-md:first:pt-1 @max-md:last:border-b-0'

/**
 * One step's fields. The other steps stay mounted but hidden, so a save
 * checks every field whichever step is open.
 */
function StepPanel({
  step,
  current,
  children
}: {
  step: RecipeStep
  current: boolean
  children: ReactNode
}) {
  const { t } = useTranslation()
  const id = useId()
  return (
    <section
      data-step={step}
      hidden={!current}
      aria-labelledby={id}
      className="grid content-start gap-6"
    >
      <h3
        id={id}
        tabIndex={-1}
        className="font-semibold text-lg outline-none"
      >
        {t(`recipes.form.steps.${step}.title`)}
      </h3>
      {children}
    </section>
  )
}

/**
 * Every field of a recipe, in steps that can be opened in any order (#356),
 * laid out for a DrawerShell: the fields scroll, and the steps and the
 * buttons stay in place.
 */
export function RecipeForm({
  recipe,
  draft,
  pendingFavourite,
  ingredients,
  recipes,
  families = [],
  knownTags = [],
  defaultServings,
  onNameChange,
  onSubmit,
  onCancel,
  saveError
}: RecipeFormProps) {
  const { t } = useTranslation()
  // Made once: the form resets whenever its defaults change, and each call
  // makes new line keys.
  const [defaultValues] = useState(() => {
    const values = toFormValues(recipe, defaultServings, draft)
    return {
      ...values,
      favourite: pendingFavourite ?? values.favourite
    }
  })
  const form = useForm({
    defaultValues,
    // An unfinished form can be sent, to be told what is missing. Nothing is
    // saved until every field is valid.
    canSubmitWhenInvalid: true,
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
  const sides = useStore(form.store, (state) => state.values.sides)
  const addSide = (side: SideRef, always: boolean) =>
    form.setFieldValue('sides', (current) => [
      ...current,
      {
        side,
        always,
        quantity:
          side.kind === 'recipe' ? form.getFieldValue('servings').trim() : '',
        followsMain: side.kind === 'recipe'
      }
    ])
  // One of the two lists of sides (#338): its picker, and a row for each
  // picked side with how much of it goes with the recipe.
  const sideFields = (list: 'always' | 'varied') => {
    const always = list === 'always'
    return (
      <div className="grid gap-2">
        <Field
          label={t(`recipes.form.sides.${list}.label`)}
          assistiveText={t(`recipes.form.sides.${list}.assistiveText`)}
          info={t(`recipes.form.sides.${list}.info`)}
        >
          {(control) => (
            <SidePicker
              control={control}
              ingredients={allIngredients}
              sideRecipes={sideRecipes}
              picked={sides
                .filter((side) => side.always === always)
                .map(({ side }) => side)}
              pickedElsewhere={sides
                .filter((side) => side.always !== always)
                .map(({ side }) => side)}
              onPick={(side) => addSide(side, always)}
              onAddNew={(name) =>
                setQuickAdd({
                  open: true,
                  target: {
                    kind: 'side',
                    always
                  },
                  name
                })
              }
            />
          )}
        </Field>
        {sides.some((side) => side.always === always) ? (
          <ul
            aria-label={t(`recipes.form.sides.${list}.picked`)}
            className="divide-y"
          >
            {sides.map(({ side, always: inAlways }, index) => {
              if (inAlways !== always) return null
              const isRecipe = side.kind === 'recipe'
              const name = sideName(side, allIngredients, recipes)
              const ingredient = isRecipe
                ? undefined
                : ingredientById(side.ingredientId)
              return (
                <li
                  key={sideKey(side)}
                  className={ROW_CLASS}
                >
                  <span className="flex min-w-0 items-center gap-1.5 text-sm">
                    <MainSideIcon
                      always={always}
                      className="size-3.5 shrink-0"
                    />
                    <span
                      className={cn('min-w-0 break-words', !name && 'italic')}
                    >
                      {name ??
                        (isRecipe
                          ? t('recipes.unknownRecipe')
                          : t('recipes.unknownIngredient'))}
                    </span>
                    {isRecipe ? (
                      <span className="sr-only">
                        {t('recipes.recipeSuffix')}
                      </span>
                    ) : null}
                  </span>
                  <form.Field
                    name={`sides[${index}].quantity`}
                    listeners={{
                      // Typing the main's own number follows it again.
                      onChange: ({ value }) => {
                        if (!isRecipe) return
                        form.setFieldValue(
                          `sides[${index}].followsMain`,
                          value.trim() === form.getFieldValue('servings').trim()
                        )
                      }
                    }}
                    validators={{
                      onChange: ({ value, fieldApi }) => {
                        // A side has no sides, so these aren't saved.
                        if (fieldApi.form.getFieldValue('kind') === 'side')
                          return undefined
                        if (isRecipe) {
                          return wholeNumberError(value, SERVINGS_LIMITS)
                            ? t('recipes.form.servings.invalid', {
                                min: SERVINGS_LIMITS.min,
                                max: SERVINGS_LIMITS.max
                              })
                            : undefined
                        }
                        const amount = parseAmount(value)
                        return amount === undefined ||
                          amount <= 0 ||
                          amount > MAX_AMOUNT
                          ? t('recipes.form.line.amountInvalid')
                          : undefined
                      }
                    }}
                  >
                    {(field) => (
                      <NumberField
                        field={field}
                        label={
                          isRecipe
                            ? t('recipes.form.servings.label')
                            : t('recipes.form.line.amountLabel')
                        }
                        required
                        inRow
                        placeholder={
                          isRecipe
                            ? undefined
                            : t('recipes.form.line.amountLabel')
                        }
                        inputMode={isRecipe ? 'numeric' : 'decimal'}
                        unit={
                          isRecipe
                            ? t('recipes.form.servings.unit')
                            : ingredient && unitShort(ingredient.baseUnit)
                        }
                      />
                    )}
                  </form.Field>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="text-muted-foreground"
                    aria-label={
                      name
                        ? t('recipes.sidePicker.remove', {
                            name
                          })
                        : t('recipes.sidePicker.removeUnnamed')
                    }
                    onClick={() => void form.removeFieldValue('sides', index)}
                  >
                    <Trash2Icon />
                  </Button>
                </li>
              )
            })}
          </ul>
        ) : null}
      </div>
    )
  }
  const familyById = (id: string | null) =>
    families.find((family) => family.id === id)
  const proteins = lineProteins(lines, allIngredients)
  const mainFamily = familyById(
    pickMainProtein(proteins, mainProteinId)?.proteinFamilyId ?? null
  )

  const steps = RECIPE_STEPS.filter(
    (step) => step !== 'sides' || kind === 'main'
  )
  // The sides that stopped the heart from being saved, by name.
  const amountless =
    recipe && pendingFavourite !== undefined
      ? sidesWithoutAmount(recipe).map(
          (side) =>
            sideName(side, allIngredients, recipes) ??
            t('recipes.unknownIngredient')
        )
      : []
  // An existing recipe opens on its summary, a new one at the start (#356).
  const [view, setView] = useState<{
    step: RecipeStep
    /** Where the focus goes; it stays on the step bar when that was used. */
    focus: StepFocus
  }>(
    amountless.length > 0
      ? {
          step: 'sides',
          focus: 'emptyAmount'
        }
      : {
          step: recipe ? 'review' : 'dish',
          focus: 'stay'
        }
  )
  const go = (step: RecipeStep, focus: StepFocus = 'heading') =>
    setView({
      step,
      focus
    })
  const bodyRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const body = bodyRef.current
    if (!body) return
    body.scrollTop = 0
    if (view.focus === 'stay') return
    const panel = body.querySelector(`[data-step="${view.step}"]`)
    const target =
      (view.focus === 'problem' &&
        panel?.querySelector<HTMLElement>('[aria-invalid="true"]')) ||
      (view.focus === 'emptyAmount' &&
        [
          ...(panel?.querySelectorAll<HTMLInputElement>(
            'input[name^="sides["]'
          ) ?? [])
        ].find((input) => !input.value)) ||
      panel?.querySelector<HTMLElement>('h3')
    target?.focus()
  }, [
    view
  ])
  const stepIndex = steps.indexOf(view.step)
  const previousStep = steps[stepIndex - 1]
  const nextStep = steps[stepIndex + 1]
  // The fields that stop a save, once one was tried. A string, so typing
  // doesn't render the form again while the list stays the same.
  const invalidFields = useStore(form.store, (state) =>
    state.submissionAttempts === 0
      ? ''
      : Object.entries(state.fieldMeta)
          .filter(([, meta]) => meta?.errors.some(Boolean))
          .map(([name]) => name)
          .join('\n')
  )
  const problems = stepProblems(
    invalidFields ? invalidFields.split('\n') : [],
    steps,
    (list, index) => {
      if (list === 'lines') {
        return ingredientById(lines[index]?.ingredientId ?? '')?.name
      }
      const side = sides[index]?.side
      return side && sideName(side, allIngredients, recipes)
    }
  )
  const incomplete = problems.map(({ step }) => step)
  const summaryRows = (values: FormValues): SummaryRow[] => {
    const named = (name: string | undefined, amount: string, unit: string) =>
      [
        name,
        amount.trim() && `${amount.trim()} ${unit}`
      ]
        .filter(Boolean)
        .join(' ')
    const sideNames = (always: boolean) =>
      values.sides
        .filter((side) => side.always === always)
        .map(({ side, quantity }) =>
          named(
            sideName(side, allIngredients, recipes) ??
              (side.kind === 'recipe'
                ? t('recipes.unknownRecipe')
                : t('recipes.unknownIngredient')),
            quantity,
            side.kind === 'recipe'
              ? t('recipes.form.servings.unit')
              : unitOf(side.ingredientId)
          )
        )
        .join(', ')
    const unitOf = (id: string) => {
      const unit = ingredientById(id)?.baseUnit
      return unit ? unitShort(unit) : ''
    }
    const answer = (question: string, yes: boolean) =>
      t('recipes.form.summary.answer', {
        question,
        answer: yes ? t('common.yes') : t('common.no')
      })
    const servings = values.servings.trim()
    const minutes = values.cookingMinutes.trim()
    const always = sideNames(true)
    const varied = sideNames(false)
    const mainProtein = pickMainProtein(
      proteins,
      values.mainProteinIngredientId
    )
    const texts: Record<Exclude<RecipeStep, 'review'>, string[]> = {
      dish: [
        values.name.trim(),
        [
          t(`recipes.form.kinds.${values.kind}.label`),
          servings &&
            t('recipes.form.summary.servings', {
              servings
            }),
          minutes &&
            (Number(minutes) === 0
              ? cookingTime(0)
              : t('recipes.form.summary.minutes', {
                  minutes
                }))
        ]
          .filter(Boolean)
          .join(' · ')
      ],
      ingredients: [
        values.lines
          .filter((line) => !isHeading(line) && line.ingredientId)
          .map((line) =>
            named(
              ingredientById(line.ingredientId)?.name ??
                t('recipes.unknownIngredient'),
              line.amount,
              unitOf(line.ingredientId)
            )
          )
          .join(', '),
        mainProtein && proteins.length > 1
          ? t('recipes.form.summary.mainProtein', {
              name: mainProtein.name
            })
          : ''
      ],
      sides:
        always || varied
          ? [
              always &&
                t('recipes.form.summary.always', {
                  names: always
                }),
              varied &&
                t('recipes.form.summary.varied', {
                  names: varied
                })
            ]
          : [
              t('recipes.form.summary.noSides')
            ],
      planning: [
        [
          answer(t('recipes.form.favourite.label'), values.favourite),
          answer(
            t('recipes.form.leftoverFriendly.label'),
            values.leftoverFriendly
          ),
          answer(t('recipes.form.freezable.label'), values.freezable)
        ].join(' · '),
        values.specialTags.length > 0
          ? t('recipes.form.summary.tags', {
              tags: values.specialTags.join(', ')
            })
          : ''
      ]
    }
    return steps.flatMap((step) =>
      step === 'review'
        ? []
        : [
            {
              step,
              texts: texts[step].filter(Boolean)
            }
          ]
    )
  }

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
        <StepNav
          steps={steps}
          current={view.step}
          incomplete={incomplete}
          onGo={(step) => go(step, 'stay')}
        />
        <div
          ref={bodyRef}
          className="grid flex-1 content-start gap-6 overflow-y-auto overscroll-contain p-4"
        >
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

          <StepPanel
            step="dish"
            current={view.step === 'dish'}
          >
            <form.Field
              name="name"
              listeners={{
                onChange: ({ value }) => onNameChange?.(value)
              }}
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
                    // So do the side recipes' servings, until changed (#338).
                    form.getFieldValue('sides').forEach((side, index) => {
                      if (!side.followsMain) return
                      form.setFieldValue(
                        `sides[${index}].quantity`,
                        servings.toString(),
                        {
                          dontRunListeners: true
                        }
                      )
                    })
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
                    assistiveText={t(
                      'recipes.form.cookingMinutes.assistiveText'
                    )}
                    info={t('recipes.form.cookingMinutes.info')}
                  />
                )}
              </form.Field>
            </div>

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
          </StepPanel>
          <StepPanel
            step="ingredients"
            current={view.step === 'ingredients'}
          >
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

                  <div className="@container">
                    {lines.map((line, index) => {
                      if (isHeading(line)) {
                        return (
                          <div
                            key={line.key}
                            className="flex items-center justify-between gap-2 py-1 @max-md:border-b @max-md:py-3"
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
                              className="text-muted-foreground"
                              aria-label={t('recipes.form.line.removeHeading', {
                                text: line.source?.text
                              })}
                              onClick={() => void linesField.removeValue(index)}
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
                            ROW_CLASS,
                            NARROW_LINE_CLASS,
                            flagged && '-mx-2 rounded-md bg-amber-500/10 px-2'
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
                                inRow
                                error={
                                  unknown
                                    ? t('recipes.form.line.ingredientGone')
                                    : fieldError(field)
                                }
                              >
                                {(control) => (
                                  <IngredientPicker
                                    className="@max-md:col-span-full"
                                    control={control}
                                    ingredients={allIngredients}
                                    usedIds={lines
                                      .filter((other) => other.key !== line.key)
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
                                inRow
                                placeholder={t('recipes.form.line.amountLabel')}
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
                            className="text-muted-foreground @max-md:col-start-3 @max-md:row-start-2"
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
                            <p className="@max-md:order-none order-2 @max-md:col-span-1 col-span-full @max-md:col-start-2 @max-md:row-start-2 text-muted-foreground text-xs">
                              {family
                                ? t('recipes.form.line.proteinWithFamily', {
                                    family: familyLabel(family)
                                  })
                                : t('recipes.form.line.protein')}
                            </p>
                          ) : null}

                          {line.source ? (
                            <div className="order-2 col-span-full grid grid-cols-[minmax(0,1fr)] gap-1.5 text-xs">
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
                                  className="h-auto min-h-8 justify-self-start whitespace-normal py-1 text-left"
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
                  </div>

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
              {(field) =>
                proteins.length > 1 ? (
                  <RadioGroupField
                    field={field}
                    label={t('recipes.form.mainProtein.label')}
                    required
                    plain
                    options={proteins.map((protein) => ({
                      value: protein.id,
                      label: protein.name
                    }))}
                    assistiveText={t('recipes.form.mainProtein.hint')}
                  />
                ) : null
              }
            </form.Field>
          </StepPanel>
          <StepPanel
            step="sides"
            current={view.step === 'sides'}
          >
            {amountless.length > 0 ? (
              <p
                role="alert"
                className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-amber-900 text-sm dark:text-amber-200"
              >
                {t('recipes.form.sides.amountForFavourite', {
                  count: amountless.length,
                  names: amountless.join(', ')
                })}
              </p>
            ) : null}
            {sideFields('always')}
            {sideFields('varied')}
          </StepPanel>
          <StepPanel
            step="planning"
            current={view.step === 'planning'}
          >
            <div className="grid gap-5">
              <form.Field name="favourite">
                {(field) => (
                  <YesNoField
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
                  <YesNoField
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
                  <YesNoField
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
          </StepPanel>
          <StepPanel
            step="review"
            current={view.step === 'review'}
          >
            {view.step === 'review' ? (
              <form.Subscribe selector={(state) => state.values}>
                {(values) => (
                  <RecipeSummary
                    rows={summaryRows(values)}
                    incomplete={incomplete}
                    onChange={(step) =>
                      go(
                        step,
                        incomplete.includes(step) ? 'problem' : 'heading'
                      )
                    }
                  />
                )}
              </form.Subscribe>
            ) : null}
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
          </StepPanel>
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
          {/* The steps and the summary show what is missing; this says it to
              screen readers, wherever the save was tried. */}
          {problems.length > 0 ? (
            <p
              role="alert"
              className="sr-only"
            >
              {[
                t('recipes.form.problems.title'),
                ...problems.map(({ step, labels }) =>
                  t('recipes.form.problems.step', {
                    step: t(`recipes.form.steps.${step}.name`),
                    fields: labels.join(', ')
                  })
                )
              ].join(' ')}
            </p>
          ) : null}
          <form.Subscribe selector={(state) => state.isSubmitting}>
            {(isSubmitting) => (
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  variant="ghost"
                  className="mr-auto"
                  onClick={onCancel}
                >
                  {t('common.cancel')}
                </Button>
                {previousStep ? (
                  <Button
                    variant="outline"
                    size="icon"
                    aria-label={t('common.back')}
                    title={t('common.back')}
                    onClick={() => go(previousStep)}
                  >
                    <ArrowLeftIcon />
                  </Button>
                ) : null}
                {/* First in the form, so Enter in a field goes on to the
                    next step instead of trying to save. */}
                {nextStep ? (
                  <Button
                    type="submit"
                    onClick={(event) => {
                      event.preventDefault()
                      go(nextStep)
                    }}
                  >
                    {t('common.next')}
                    <ArrowRightIcon />
                  </Button>
                ) : null}
                {/* Never greyed out for a missing field: saving then says
                    what is missing. */}
                <Button
                  type="submit"
                  variant={nextStep ? 'outline' : 'default'}
                  disabled={isSubmitting}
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
            addSide(
              {
                kind: 'ingredient',
                ingredientId: ingredient.id
              },
              target.always
            )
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
