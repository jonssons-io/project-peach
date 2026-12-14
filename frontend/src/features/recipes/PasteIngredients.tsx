import { useMutation } from '@tanstack/react-query'
import { ClipboardPasteIcon } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Field } from '@/components/form/Field'
import { Button } from '@/components/ui/button'
import { type IngredientLineDraft, parseIngredientLines } from './api'
import { PASTE_LIMITS } from './import'

/** The non-blank lines of pasted text, as the backend counts them. */
function pastedLineCount(text: string): number {
  return text.split('\n').filter((line) => line.trim() !== '').length
}

/**
 * The paste-the-ingredients box (#249): for a page that can't be imported
 * (Coop's) or a recipe from a book. The text goes to the line parser, and the
 * lines come back the same shape as an import's, to be added to the form.
 */
export function PasteIngredients({
  onLines
}: {
  /** Called with the parsed lines, in the order pasted. */
  onLines: (lines: IngredientLineDraft[]) => void
}) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const parse = useMutation({
    mutationFn: parseIngredientLines,
    onSuccess: (lines) => {
      onLines(lines)
      setText('')
      setOpen(false)
    }
  })

  if (!open) {
    return (
      <Button
        variant="outline"
        onClick={() => setOpen(true)}
      >
        <ClipboardPasteIcon />
        {t('recipes.paste.open')}
      </Button>
    )
  }

  const count = pastedLineCount(text)
  const tooMany = count > PASTE_LIMITS.lines
  const error = tooMany
    ? t('recipes.paste.tooMany', {
        max: PASTE_LIMITS.lines
      })
    : parse.isError
      ? t('recipes.paste.failed')
      : undefined

  return (
    <div className="grid w-full gap-2 rounded-md border p-3">
      <Field
        label={t('recipes.paste.label')}
        assistiveText={t('recipes.paste.assistiveText')}
        error={error}
      >
        {(control) => (
          <textarea
            {...control}
            rows={6}
            value={text}
            maxLength={PASTE_LIMITS.characters}
            placeholder={t('recipes.paste.placeholder')}
            className="w-full min-w-0 resize-y rounded-md border border-input bg-transparent px-3 py-2 text-base shadow-xs outline-none transition-[color,box-shadow] placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-invalid:border-destructive md:text-sm dark:bg-input/30"
            onChange={(event) => {
              setText(event.target.value)
              parse.reset()
            }}
          />
        )}
      </Field>
      <div className="flex justify-end gap-2">
        <Button
          variant="outline"
          onClick={() => {
            setOpen(false)
            parse.reset()
          }}
        >
          {t('common.cancel')}
        </Button>
        <Button
          disabled={count === 0 || tooMany || parse.isPending}
          onClick={() => parse.mutate(text)}
        >
          {parse.isPending
            ? t('recipes.paste.reading')
            : t('recipes.paste.read')}
        </Button>
      </div>
    </div>
  )
}
