import { useForm } from '@tanstack/react-form'
import { useMutation } from '@tanstack/react-query'
import { Loader2Icon } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { useTranslation } from 'react-i18next'
import { DrawerShell } from '@/components/drawer/DrawerShell'
import { TextField } from '@/components/form/TextField'
import { Button } from '@/components/ui/button'
import { importRecipe, RECIPE_LIMITS, type RecipeDraft } from './api'
import {
  emptyDraft,
  IMPORT_TIMEOUT_MS,
  type ImportError,
  importErrorKind
} from './import'

function isHttpUrl(text: string): boolean {
  try {
    const url = new URL(text)
    return url.protocol === 'http:' || url.protocol === 'https:'
  } catch {
    return false
  }
}

type ImportDrawerProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  /**
   * Called with the draft to review: what the page gave, or, when the user
   * goes on by hand after a failure, an empty one with the link kept.
   */
  onDraft: (draft: RecipeDraft) => void
}

/**
 * "Import from link" (#249): the link of a recipe page, progress while the
 * backend reads it, then the draft goes to the recipe form to be reviewed.
 * Nothing is saved here.
 */
export function ImportDrawer({
  open,
  onOpenChange,
  onDraft
}: ImportDrawerProps) {
  const { t } = useTranslation()
  return (
    <DrawerShell
      open={open}
      onOpenChange={onOpenChange}
      title={t('recipes.import.title')}
      description={t('recipes.import.description')}
    >
      {open ? (
        <ImportPanel
          onClose={() => onOpenChange(false)}
          onDraft={onDraft}
        />
      ) : null}
    </DrawerShell>
  )
}

function ImportPanel({
  onClose,
  onDraft
}: {
  onClose: () => void
  onDraft: (draft: RecipeDraft) => void
}) {
  const { t } = useTranslation()
  // Aborts the request: after the wait limit, or when the drawer closes.
  const controller = useRef<AbortController | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  useEffect(
    () => () => {
      clearTimeout(timer.current)
      controller.current?.abort()
    },
    []
  )

  const read = useMutation({
    mutationFn: (url: string) => {
      const abort = new AbortController()
      controller.current = abort
      clearTimeout(timer.current)
      timer.current = setTimeout(() => abort.abort(), IMPORT_TIMEOUT_MS)
      return importRecipe(url, abort.signal).finally(() =>
        clearTimeout(timer.current)
      )
    },
    onSuccess: (draft) => onDraft(draft)
  })

  const form = useForm({
    defaultValues: {
      url: ''
    },
    onSubmit: ({ value }) => {
      read.mutate(value.url.trim())
    }
  })

  const failure: ImportError | undefined = read.isError
    ? importErrorKind(read.error)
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
          name="url"
          validators={{
            onChange: ({ value }) => {
              const url = value.trim()
              if (!url) return t('recipes.import.url.required')
              if (url.length > RECIPE_LIMITS.sourceUrl) {
                return t('recipes.import.url.tooLong', {
                  max: RECIPE_LIMITS.sourceUrl
                })
              }
              return isHttpUrl(url)
                ? undefined
                : t('recipes.import.url.invalid')
            }
          }}
        >
          {(field) => (
            <TextField
              field={field}
              label={t('recipes.import.url.label')}
              required
              type="text"
              placeholder={t('recipes.import.url.placeholder')}
              autoComplete="url"
              assistiveText={t('recipes.import.url.assistiveText')}
            />
          )}
        </form.Field>

        {read.isPending ? (
          <p
            role="status"
            className="flex items-center gap-2 text-muted-foreground text-sm"
          >
            <Loader2Icon className="animate-spin" />
            {t('recipes.import.progress')}
          </p>
        ) : null}

        {failure ? (
          <div
            role="alert"
            className="grid gap-3 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-amber-900 text-sm dark:text-amber-200"
          >
            <p className="font-medium">
              {t(
                failure === 'other'
                  ? 'recipes.import.errors.otherTitle'
                  : 'recipes.import.errors.unreadableTitle'
              )}
            </p>
            <p>{t(`recipes.import.errors.${failure}`)}</p>
            <Button
              variant="outline"
              className="justify-self-start"
              onClick={() =>
                onDraft(emptyDraft(form.getFieldValue('url').trim()))
              }
            >
              {t('recipes.import.errors.manual')}
            </Button>
          </div>
        ) : null}
      </div>

      <div className="flex shrink-0 justify-end gap-2 border-t p-4">
        <Button
          variant="outline"
          onClick={onClose}
        >
          {t('common.cancel')}
        </Button>
        <form.Subscribe selector={(state) => state.canSubmit}>
          {(canSubmit) => (
            <Button
              type="submit"
              disabled={!canSubmit || read.isPending}
            >
              {read.isPending
                ? t('recipes.import.reading')
                : t('recipes.import.submit')}
            </Button>
          )}
        </form.Subscribe>
      </div>
    </form>
  )
}
