import { useForm } from '@tanstack/react-form'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { offlineSaveMessage } from '@/api/offline'
import { isConflict } from '@/api/problem'
import { DrawerShell } from '@/components/drawer/DrawerShell'
import { TextField } from '@/components/form/TextField'
import { Button } from '@/components/ui/button'
import {
  type StoreCategory,
  storeCategoriesQueryOptions,
  useRenameStoreCategory
} from './api'
import { categoryNameTakenMessage, sameName } from './labels'

type StoreCategoryDrawerProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** The category to rename. Stays set while the drawer animates closed. */
  category?: StoreCategory
}

/** Renames a store category in a drawer, saving through the API. */
export function StoreCategoryDrawer({
  open,
  onOpenChange,
  category
}: StoreCategoryDrawerProps) {
  const { t } = useTranslation()
  return (
    <DrawerShell
      open={open}
      onOpenChange={onOpenChange}
      title={t('ingredients.categoryDrawer.title')}
      description={t('ingredients.categoryDrawer.description')}
    >
      {open && category ? (
        <RenameForm
          category={category}
          onClose={() => onOpenChange(false)}
        />
      ) : null}
    </DrawerShell>
  )
}

function RenameForm({
  category,
  onClose
}: {
  category: StoreCategory
  onClose: () => void
}) {
  const { t } = useTranslation()
  const categories = useQuery(storeCategoriesQueryOptions())
  const rename = useRenameStoreCategory()
  const others = (categories.data ?? []).filter((c) => c.id !== category.id)

  const form = useForm({
    defaultValues: {
      name: category.name
    },
    onSubmit: async ({ value }) => {
      const name = value.name.trim()
      // Unchanged: nothing to save.
      if (name === category.name) {
        onClose()
        return
      }
      try {
        await rename.mutateAsync({
          id: category.id,
          name
        })
        onClose()
      } catch {
        // Shown through rename.isError.
      }
    }
  })

  const saveError = rename.isError
    ? isConflict(rename.error)
      ? categoryNameTakenMessage(rename.variables.name)
      : (offlineSaveMessage(rename.error) ?? t('ingredients.errors.saveFailed'))
    : undefined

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
              if (!name) return t('ingredients.categoryDrawer.nameRequired')
              if (name.length > 100)
                return t('ingredients.categoryDrawer.nameTooLong')
              if (others.some((other) => sameName(other.name, name))) {
                return categoryNameTakenMessage(name)
              }
              return undefined
            }
          }}
        >
          {(field) => (
            <TextField
              field={field}
              label={t('ingredients.categoryDrawer.nameLabel')}
              required
              placeholder={t('ingredients.categoryDrawer.namePlaceholder')}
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
                onClick={onClose}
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
