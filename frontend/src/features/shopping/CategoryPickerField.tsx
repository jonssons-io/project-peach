import type { AnyFieldApi } from '@tanstack/react-form'
import { PlusIcon } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { offlineSaveMessage } from '@/api/offline'
import { isConflict } from '@/api/problem'
import { SelectField } from '@/components/form/SelectField'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import {
  type StoreCategory,
  useCreateStoreCategory
} from '@/features/ingredients/api'
import {
  duplicateCategoryMessage,
  sameName,
  sortCategories,
  uncategorised
} from '@/features/ingredients/labels'

type CategoryPickerFieldProps = {
  /** A TanStack Form field whose value is a store category id, or ''. */
  field: AnyFieldApi
  /** In the order they should be listed. */
  categories: StoreCategory[]
}

/**
 * The store category picker of the item forms, with "Utan kategori", and a
 * way to add a new category without leaving the drawer (it's selected once
 * added). Adding a category needs the signal: it isn't queued offline.
 */
export function CategoryPickerField({
  field,
  categories
}: CategoryPickerFieldProps) {
  const { t } = useTranslation()
  const create = useCreateStoreCategory()
  // Added here, listed even before the parent's list has refetched.
  const [added, setAdded] = useState<StoreCategory[]>([])
  const [adding, setAdding] = useState(false)
  const [name, setName] = useState('')
  const [error, setError] = useState<string>()
  const options = sortCategories([
    ...categories,
    ...added.filter((a) => !categories.some((c) => c.id === a.id))
  ])

  const close = () => {
    setAdding(false)
    setName('')
    setError(undefined)
  }

  const add = async () => {
    const trimmed = name.trim()
    if (!trimmed) {
      setError(t('ingredients.form.category.newNameRequired'))
      return
    }
    const existing = options.find((c) => sameName(c.name, trimmed))
    if (existing) {
      field.handleChange(existing.id)
      close()
      return
    }
    try {
      const category = await create.mutateAsync({
        name: trimmed
      })
      setAdded((list) => [
        ...list,
        category
      ])
      field.handleChange(category.id)
      close()
    } catch (failure) {
      setError(
        isConflict(failure)
          ? duplicateCategoryMessage(trimmed)
          : (offlineSaveMessage(error) ??
              t('ingredients.form.category.addFailed'))
      )
    }
  }

  return (
    <div className="grid gap-3">
      <SelectField
        field={field}
        label={t('shopping.extraItem.categoryLabel')}
        assistiveText={t('shopping.extraItem.categoryAssistive')}
        options={[
          {
            value: '',
            label: uncategorised()
          },
          ...options.map((category) => ({
            value: category.id,
            label: category.name
          }))
        ]}
      />
      {adding ? (
        <div className="grid gap-1.5 rounded-md border border-dashed p-3">
          <div className="flex gap-2">
            <Input
              autoComplete="off"
              aria-label={t('ingredients.form.category.new')}
              placeholder={t('ingredients.form.category.newPlaceholder')}
              value={name}
              onChange={(event) => {
                setName(event.target.value)
                setError(undefined)
              }}
              onKeyDown={(event) => {
                // Enter adds the category instead of saving the item.
                if (event.key === 'Enter') {
                  event.preventDefault()
                  void add()
                }
              }}
              aria-invalid={error ? true : undefined}
            />
            <Button
              variant="outline"
              disabled={create.isPending}
              onClick={() => void add()}
            >
              {create.isPending
                ? t('ingredients.form.category.adding')
                : t('common.add')}
            </Button>
            <Button
              variant="ghost"
              onClick={close}
            >
              {t('common.cancel')}
            </Button>
          </div>
          {error ? (
            <p
              role="alert"
              className="text-destructive text-xs"
            >
              {error}
            </p>
          ) : null}
        </div>
      ) : (
        <Button
          variant="ghost"
          size="sm"
          className="justify-self-start"
          onClick={() => setAdding(true)}
        >
          <PlusIcon />
          {t('ingredients.form.category.new')}
        </Button>
      )}
    </div>
  )
}
