import { useForm, useStore } from '@tanstack/react-form'
import { Link } from '@tanstack/react-router'
import { NumberField } from '@/components/form/NumberField'
import { SelectField } from '@/components/form/SelectField'
import { Button } from '@/components/ui/button'
import type { Ingredient } from '@/features/ingredients/api'
import { unitShort } from '@/features/ingredients/labels'
import type { FreezerPack, FreezerPackInput } from './api'
import { freezableIngredients } from './labels'

export const MAX_PACK_SIZE = 100_000
export const MAX_PACK_COUNT = 20

type FormValues = {
  ingredientId: string
  /** Kept as text while editing. */
  size: string
  count: string
}

function toFormValues(
  pack: FreezerPack | undefined,
  ingredientId: string
): FormValues {
  return {
    ingredientId: pack?.ingredientId ?? ingredientId,
    size: pack?.size.toString() ?? '',
    count: '1'
  }
}

export type PackFormValues = {
  input: FreezerPackInput
  /** How many identical packs to add. Always 1 when editing. */
  count: number
}

export function toInput(values: FormValues): PackFormValues {
  return {
    input: {
      ingredientId: values.ingredientId,
      size: Number(values.size.trim())
    },
    count: Number(values.count.trim())
  }
}

function wholeNumberError(value: string, min: number, max: number) {
  const n = Number(value.trim())
  if (value.trim() === '' || !Number.isInteger(n) || n < min || n > max) {
    return `Ange ett heltal mellan ${min} och ${max.toLocaleString('sv')}.`
  }
  return undefined
}

export type PackFormProps = {
  /** The pack to edit. Leave out to add new packs. */
  pack?: FreezerPack
  /** Preselects the ingredient of new packs. */
  initialIngredientId?: string
  /** Every ingredient; only the ones that can be frozen are offered. */
  ingredients: Ingredient[]
  onSubmit: (values: PackFormValues) => Promise<void>
  onCancel: () => void
  saveFailed?: boolean
}

/**
 * A freezer pack's fields, laid out for a DrawerShell: the fields scroll
 * and the buttons stay at the bottom. Adding can create several identical
 * packs at once.
 */
export function PackForm({
  pack,
  initialIngredientId = '',
  ingredients,
  onSubmit,
  onCancel,
  saveFailed = false
}: PackFormProps) {
  const freezable = freezableIngredients(ingredients)
  // An edited pack keeps its ingredient listed, even if it can no longer
  // be frozen.
  const current = pack
    ? ingredients.find((i) => i.id === pack.ingredientId)
    : undefined
  const options = [
    ...freezable,
    ...(current && !current.canBeFrozen
      ? [
          current
        ]
      : [])
  ]
  const form = useForm({
    defaultValues: toFormValues(pack, initialIngredientId),
    onSubmit: ({ value }) => onSubmit(toInput(value))
  })
  const ingredientId = useStore(
    form.store,
    (state) => state.values.ingredientId
  )
  const ingredient = ingredients.find((i) => i.id === ingredientId)

  if (options.length === 0) {
    return (
      <div className="grid justify-items-start gap-3 p-4 text-sm">
        <p>Inga ingredienser är markerade att de kan frysas.</p>
        <p className="text-muted-foreground">
          Bocka i ”Kan frysas” på en ingrediens för att kunna lägga den i
          frysen.
        </p>
        <Link
          to="/ingredients"
          className="font-medium underline underline-offset-4"
        >
          Till ingredienserna
        </Link>
      </div>
    )
  }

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
          name="ingredientId"
          validators={{
            onChange: ({ value }) =>
              value ? undefined : 'Välj vad som ska i frysen.'
          }}
        >
          {(field) => (
            <SelectField
              field={field}
              label="Ingrediens"
              required
              assistiveText="Bara ingredienser som kan frysas visas"
              options={[
                {
                  value: '',
                  label: 'Välj ingrediens'
                },
                ...options.map((i) => ({
                  value: i.id,
                  label: i.name
                }))
              ]}
            />
          )}
        </form.Field>

        <form.Field
          name="size"
          validators={{
            onChange: ({ value }) => wholeNumberError(value, 1, MAX_PACK_SIZE)
          }}
        >
          {(field) => (
            <NumberField
              field={field}
              label="Storlek"
              required
              unit={ingredient ? unitShort(ingredient.baseUnit) : undefined}
              placeholder={
                ingredient?.baseUnit === 'pieces' ? 't.ex. 8' : 't.ex. 500'
              }
              assistiveText={
                ingredient?.freezerMode === 'loose'
                  ? 'Hur mycket som finns i påsen'
                  : 'Hur mycket förpackningen innehåller'
              }
              className="max-w-48"
            />
          )}
        </form.Field>

        {pack ? null : (
          <form.Field
            name="count"
            validators={{
              onChange: ({ value }) =>
                wholeNumberError(value, 1, MAX_PACK_COUNT)
            }}
          >
            {(field) => (
              <NumberField
                field={field}
                label="Antal förpackningar"
                required
                unit="st"
                assistiveText="Lika stora förpackningar läggs till en och en"
                className="max-w-48"
              />
            )}
          </form.Field>
        )}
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
  )
}
