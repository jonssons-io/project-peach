import { useForm, useStore } from '@tanstack/react-form'
import { PlusIcon, Trash2Icon } from 'lucide-react'
import { useState } from 'react'
import { CheckboxField } from '@/components/form/CheckboxField'
import { Field, fieldError, RequiredMark } from '@/components/form/Field'
import { NumberField } from '@/components/form/NumberField'
import { TextareaField } from '@/components/form/TextareaField'
import { TextField } from '@/components/form/TextField'
import { Button } from '@/components/ui/button'
import type { Ingredient } from '@/features/ingredients/api'
import { FrozenIcon } from '@/features/ingredients/icons'
import { IngredientDrawer } from '@/features/ingredients/IngredientDrawer'
import { unitShort } from '@/features/ingredients/labels'
import { LIMITS } from '@/features/settings/settings'
import type { Recipe, RecipeInput } from './api'
import { IngredientPicker } from './IngredientPicker'
import { LeftoverIcon } from './RecipeDetails'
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
}

type FormValues = {
  name: string
  servings: string
  cookingMinutes: string
  lines: LineValues[]
  instructions: string
  sourceUrl: string
  leftoverFriendly: boolean
  freezable: boolean
}

let lineCounter = 0
function newLine(ingredientId = '', amount = ''): LineValues {
  lineCounter += 1
  return {
    key: `line-${lineCounter}`,
    ingredientId,
    amount
  }
}

function toFormValues(
  recipe: Recipe | undefined,
  defaultServings: number
): FormValues {
  return {
    name: recipe?.name ?? '',
    servings: (recipe?.servings ?? defaultServings).toString(),
    cookingMinutes: recipe?.cookingMinutes.toString() ?? '',
    lines: recipe
      ? recipe.lines.map((line) =>
          newLine(line.ingredientId, amountText(line.amount))
        )
      : [
          newLine()
        ],
    instructions: recipe?.instructions ?? '',
    sourceUrl: recipe?.sourceUrl ?? '',
    leftoverFriendly: recipe?.leftoverFriendly ?? false,
    freezable: recipe?.freezable ?? false
  }
}

export function toInput(values: FormValues): RecipeInput {
  const instructions = values.instructions.trim()
  const sourceUrl = values.sourceUrl.trim()
  return {
    name: values.name.trim(),
    servings: Number(values.servings.trim()),
    cookingMinutes: Number(values.cookingMinutes.trim()),
    lines: values.lines.map((line) => ({
      ingredientId: line.ingredientId,
      amount: parseAmount(line.amount) ?? 0
    })),
    instructions: instructions || null,
    sourceUrl: sourceUrl || null,
    leftoverFriendly: values.leftoverFriendly,
    freezable: values.freezable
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
  ingredients: Ingredient[]
  /** Base servings of a new recipe: the household's default. */
  defaultServings: number
  onSubmit: (input: RecipeInput) => Promise<void>
  onCancel: () => void
  saveFailed?: boolean
}

/** The quick-add drawer, and which line it picks the new ingredient for. */
type QuickAdd = {
  open: boolean
  lineKey?: string
  name?: string
}

/**
 * Every field of a recipe, laid out for a DrawerShell: the fields scroll
 * and the buttons stay at the bottom.
 */
export function RecipeForm({
  recipe,
  ingredients,
  defaultServings,
  onSubmit,
  onCancel,
  saveFailed = false
}: RecipeFormProps) {
  // Made once: the form resets whenever its defaults change, and each call
  // makes new line keys.
  const [defaultValues] = useState(() => toFormValues(recipe, defaultServings))
  const form = useForm({
    defaultValues,
    onSubmit: ({ value }) => onSubmit(toInput(value))
  })
  const lines = useStore(form.store, (state) => state.values.lines)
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
          <form.Field
            name="name"
            validators={{
              onChange: ({ value }) => {
                const name = value.trim()
                if (!name) return 'Fyll i ett namn.'
                if (name.length > 100)
                  return 'Korta namnet till högst 100 tecken.'
                return undefined
              }
            }}
          >
            {(field) => (
              <TextField
                field={field}
                label="Namn"
                required
                placeholder="t.ex. Fläskfilé med gräddsås"
              />
            )}
          </form.Field>

          <div className="grid grid-cols-2 gap-4">
            <form.Field
              name="servings"
              validators={{
                onChange: ({ value }) =>
                  wholeNumberError(value, SERVINGS_LIMITS)
                    ? `Ange ett heltal mellan ${SERVINGS_LIMITS.min} och ${SERVINGS_LIMITS.max}.`
                    : undefined
              }}
            >
              {(field) => (
                <NumberField
                  field={field}
                  label="Portioner"
                  required
                  unit="port."
                  assistiveText="Mängderna gäller för så många"
                />
              )}
            </form.Field>

            <form.Field
              name="cookingMinutes"
              validators={{
                onChange: ({ value }) =>
                  wholeNumberError(value, MINUTES_LIMITS)
                    ? `Ange minuter, ${MINUTES_LIMITS.min}–${MINUTES_LIMITS.max}.`
                    : undefined
              }}
            >
              {(field) => (
                <NumberField
                  field={field}
                  label="Tillagningstid"
                  required
                  unit="min"
                  placeholder="30"
                  assistiveText="Från start till servering"
                  info="Planeringen jämför den med hur mycket tid ni har att laga mat varje dag."
                />
              )}
            </form.Field>
          </div>

          <div className="grid gap-4">
            <form.Field name="leftoverFriendly">
              {(field) => (
                <CheckboxField
                  field={field}
                  label="Restvänlig"
                  icon={<LeftoverIcon />}
                  assistiveText="Blir lika gott att äta dagen efter"
                  info="Planeringen kan lägga in en restdag efter den."
                />
              )}
            </form.Field>
            <form.Field name="freezable">
              {(field) => (
                <CheckboxField
                  field={field}
                  label="Går att frysa"
                  icon={<FrozenIcon />}
                  assistiveText="Tål att frysas när den är lagad"
                  info="Planeringen kan föreslå att ni lagar dubbelt och fryser resten."
                />
              )}
            </form.Field>
          </div>

          <form.Field
            name="lines"
            mode="array"
            validators={{
              onChange: ({ value }) =>
                value.length === 0
                  ? 'Lägg till minst en ingrediens.'
                  : undefined
            }}
          >
            {(linesField) => (
              <fieldset className="grid gap-3">
                <legend className="mb-1 grid gap-1">
                  <span className="font-medium text-sm">
                    Ingredienser
                    <RequiredMark />
                  </span>
                  <span className="text-muted-foreground text-xs">
                    Mängden för hela receptet, i ingrediensens enhet
                  </span>
                </legend>

                {lines.map((line, index) => {
                  const ingredient = ingredientById(line.ingredientId)
                  const unknown = line.ingredientId !== '' && !ingredient
                  return (
                    <div
                      key={line.key}
                      className="grid grid-cols-[1fr_7rem_auto] items-start gap-2 rounded-md border p-3"
                    >
                      <form.Field
                        name={`lines[${index}].ingredientId`}
                        validators={{
                          onChange: ({ value }) =>
                            value
                              ? undefined
                              : 'Välj en ingrediens i listan, eller lägg till den som ny.'
                        }}
                      >
                        {(field) => (
                          <Field
                            label="Ingrediens"
                            required
                            error={
                              unknown
                                ? 'Ingrediensen finns inte längre. Välj en annan.'
                                : fieldError(field)
                            }
                          >
                            {(control) => (
                              <IngredientPicker
                                control={control}
                                ingredients={allIngredients}
                                usedIds={lines
                                  .filter((other) => other.key !== line.key)
                                  .map((other) => other.ingredientId)}
                                value={field.state.value}
                                onChange={field.handleChange}
                                onBlur={field.handleBlur}
                                onAddNew={(name) =>
                                  setQuickAdd({
                                    open: true,
                                    lineKey: line.key,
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
                        validators={{
                          onChange: ({ value }) => {
                            const amount = parseAmount(value)
                            if (
                              amount === undefined ||
                              amount <= 0 ||
                              amount > MAX_AMOUNT
                            ) {
                              return 'Ange en mängd över 0, t.ex. 250 eller 1,5.'
                            }
                            return undefined
                          }
                        }}
                      >
                        {(field) => (
                          <NumberField
                            field={field}
                            label="Mängd"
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
                        aria-label={`Ta bort ${ingredient?.name ?? 'raden'}`}
                        onClick={() => void linesField.removeValue(index)}
                      >
                        <Trash2Icon />
                      </Button>
                    </div>
                  )
                })}

                {fieldError(linesField) ? (
                  <p
                    role="alert"
                    className="text-destructive text-xs"
                  >
                    {fieldError(linesField)}
                  </p>
                ) : null}

                <Button
                  variant="outline"
                  className="justify-self-start"
                  onClick={() => linesField.pushValue(newLine())}
                >
                  <PlusIcon />
                  Lägg till ingrediens
                </Button>
              </fieldset>
            )}
          </form.Field>

          <form.Field name="instructions">
            {(field) => (
              <TextareaField
                field={field}
                label="Gör så här"
                placeholder="Ett steg per rad"
                rows={6}
              />
            )}
          </form.Field>

          <form.Field
            name="sourceUrl"
            validators={{
              onChange: ({ value }) =>
                value.trim() && !isHttpUrl(value.trim())
                  ? 'Ange en hel länk som börjar med https://, eller lämna tomt.'
                  : undefined
            }}
          >
            {(field) => (
              <TextField
                field={field}
                label="Källa"
                placeholder="https://…"
                autoComplete="url"
                assistiveText="Länk till var receptet kommer ifrån"
              />
            )}
          </form.Field>
        </div>

        <div className="grid shrink-0 gap-3 border-t p-4">
          {saveFailed ? (
            <p
              role="alert"
              className="text-destructive text-sm"
            >
              Det gick inte att spara. Försök igen.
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
          const index = form
            .getFieldValue('lines')
            .findIndex((line) => line.key === quickAdd.lineKey)
          if (index !== -1) {
            form.setFieldValue(`lines[${index}].ingredientId`, ingredient.id)
          }
        }}
      />
    </>
  )
}
