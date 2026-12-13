import { useForm } from '@tanstack/react-form'
import { useTranslation } from 'react-i18next'
import { SelectField } from '@/components/form/SelectField'
import { TextField } from '@/components/form/TextField'
import { Button } from '@/components/ui/button'
import type { BaseUnit, StoreCategory } from '@/features/ingredients/api'
import { baseUnits } from '@/features/ingredients/labels'
import { CategoryPickerField } from './CategoryPickerField'
import { MAX_NAME_LENGTH } from './ExtraItemDrawer'
import { sameUsualName, type UsualItem, type UsualItemInput } from './usual-api'

type FormValues = {
  name: string
  /** Empty for none. */
  storeCategoryId: string
  /** Empty for none. */
  unit: BaseUnit | ''
}

/** The form's values as the item's fields; the name is trimmed. */
export function toUsualInput(values: FormValues): UsualItemInput {
  return {
    name: values.name.trim(),
    storeCategoryId: values.storeCategoryId || null,
    unit: values.unit || null
  }
}

/** Adds or changes a usual item. Shown inside the Lägg till vara drawer. */
export function UsualItemForm({
  item,
  initialName = '',
  items,
  categories,
  onSubmit,
  onCancel
}: {
  item?: UsualItem
  initialName?: string
  items: UsualItem[]
  categories: StoreCategory[]
  onSubmit: (input: UsualItemInput) => void
  onCancel: () => void
}) {
  const { t } = useTranslation()
  const form = useForm({
    defaultValues: {
      name: item?.name ?? initialName,
      storeCategoryId: item?.storeCategoryId ?? '',
      unit: item?.unit ?? ''
    } satisfies FormValues,
    onSubmit: ({ value }) => onSubmit(toUsualInput(value))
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
        <h3 className="font-semibold">
          {item
            ? t('shopping.usual.drawer.titleEdit')
            : t('shopping.usual.drawer.titleAdd')}
        </h3>
        <form.Field
          name="name"
          validators={{
            onChange: ({ value }) => {
              const name = value.trim()
              if (name === '') return t('shopping.usual.drawer.nameRequired')
              if (name.length > MAX_NAME_LENGTH) {
                return t('shopping.usual.drawer.nameTooLong', {
                  max: MAX_NAME_LENGTH
                })
              }
              if (
                items.some(
                  (other) =>
                    other.id !== item?.id && sameUsualName(other.name, name)
                )
              ) {
                return t('shopping.usual.drawer.nameTaken')
              }
              return undefined
            }
          }}
        >
          {(field) => (
            <TextField
              field={field}
              label={t('shopping.usual.drawer.nameLabel')}
              required
              placeholder={t('shopping.usual.drawer.namePlaceholder')}
            />
          )}
        </form.Field>

        <form.Field name="storeCategoryId">
          {(field) => (
            <CategoryPickerField
              field={field}
              categories={categories}
            />
          )}
        </form.Field>

        <form.Field name="unit">
          {(field) => (
            <SelectField
              field={field}
              label={t('shopping.usual.drawer.unitLabel')}
              assistiveText={t('shopping.usual.drawer.unitAssistive')}
              options={[
                {
                  value: '',
                  label: t('shopping.usual.drawer.unitNone')
                },
                ...baseUnits().map((unit) => ({
                  value: unit.value,
                  label: unit.short
                }))
              ]}
              className="w-40"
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
              {item ? t('common.save') : t('common.add')}
            </Button>
          )}
        </form.Subscribe>
      </div>
    </form>
  )
}
