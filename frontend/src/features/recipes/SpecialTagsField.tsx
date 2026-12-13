import type { AnyFieldApi } from '@tanstack/react-form'
import { PlusIcon, XIcon } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Field, fieldError } from '@/components/form/Field'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import { RECIPE_LIMITS } from './api'
import { sameTag } from './protein'

export const MAX_TAG_LENGTH = 30

/** A special tag as a violet pill, optionally with a remove button. */
export function TagChip({
  children,
  onRemove,
  small = false
}: {
  children: string
  /** Shows a remove button in the chip. */
  onRemove?: () => void
  small?: boolean
}) {
  const { t } = useTranslation()
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-full bg-violet-500/10 text-violet-800 dark:text-violet-300',
        small ? 'px-2 py-0.5 text-xs' : 'h-7 px-2.5 text-sm',
        onRemove && 'pr-1'
      )}
    >
      {children}
      {onRemove ? (
        <button
          type="button"
          aria-label={t('recipes.specialTags.removeTag', {
            tag: children
          })}
          title={t('common.remove')}
          onClick={onRemove}
          className="flex size-5 cursor-pointer items-center justify-center rounded-full outline-none hover:bg-violet-500/20 focus-visible:ring-[3px] focus-visible:ring-ring/50 [&_svg]:size-3.5"
        >
          <XIcon />
        </button>
      ) : null}
    </span>
  )
}

type SpecialTagsFieldProps = {
  /** A TanStack Form field whose value is the list of tags. */
  field: AnyFieldApi
  /** Tags already used on the household's recipes, offered to tap. */
  knownTags: string[]
}

/**
 * The recipe's special tags as removable chips, with a box to type a new
 * one (Enter adds it) and the household's other tags to tap.
 */
export function SpecialTagsField({ field, knownTags }: SpecialTagsFieldProps) {
  const { t } = useTranslation()
  const tags: string[] = field.state.value
  const [text, setText] = useState('')
  const [error, setError] = useState<string>()
  const unused = knownTags.filter(
    (known) => !tags.some((tag) => sameTag(tag, known))
  )

  const add = (value: string) => {
    const tag = value.trim()
    if (!tag) return
    if (tag.length > MAX_TAG_LENGTH) {
      setError(
        t('recipes.specialTags.tooLong', {
          max: MAX_TAG_LENGTH
        })
      )
      return
    }
    // The household's spelling, if the tag is already used elsewhere.
    const known = knownTags.find((k) => sameTag(k, tag)) ?? tag
    const isNew = !tags.some((other) => sameTag(other, known))
    if (isNew && tags.length >= RECIPE_LIMITS.specialTags) {
      setError(
        t('recipes.specialTags.tooMany', {
          max: RECIPE_LIMITS.specialTags
        })
      )
      return
    }
    if (isNew) {
      field.handleChange([
        ...tags,
        known
      ])
    }
    setText('')
    setError(undefined)
  }

  return (
    <Field
      label={t('recipes.specialTags.label')}
      assistiveText={t('recipes.specialTags.assistiveText')}
      info={t('recipes.specialTags.info')}
      error={error ?? fieldError(field)}
    >
      {(control) => (
        <div className="grid gap-2">
          {tags.length > 0 ? (
            <ul
              aria-label={t('recipes.specialTags.pickedLabel')}
              className="flex flex-wrap gap-1.5"
            >
              {tags.map((tag) => (
                <li key={tag}>
                  <TagChip
                    onRemove={() =>
                      field.handleChange(tags.filter((other) => other !== tag))
                    }
                  >
                    {tag}
                  </TagChip>
                </li>
              ))}
            </ul>
          ) : null}
          <div className="flex gap-2">
            <Input
              {...control}
              autoComplete="off"
              placeholder={t('recipes.specialTags.placeholder')}
              value={text}
              onChange={(event) => {
                setText(event.target.value)
                setError(undefined)
              }}
              onBlur={field.handleBlur}
              onKeyDown={(event) => {
                // Enter adds the tag instead of saving the recipe.
                if (event.key === 'Enter') {
                  event.preventDefault()
                  add(text)
                }
              }}
            />
            <Button
              variant="outline"
              disabled={!text.trim()}
              onClick={() => add(text)}
            >
              <PlusIcon />
              {t('common.add')}
            </Button>
          </div>
          {unused.length > 0 ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-muted-foreground text-xs">
                {t('recipes.specialTags.used')}
              </span>
              {unused.map((tag) => (
                <button
                  key={tag}
                  type="button"
                  aria-label={t('recipes.specialTags.addTag', {
                    tag
                  })}
                  onClick={() => add(tag)}
                  className="inline-flex h-7 cursor-pointer items-center gap-1 rounded-full border border-dashed px-2.5 text-sm outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 [&_svg]:size-3.5"
                >
                  <PlusIcon />
                  {tag}
                </button>
              ))}
            </div>
          ) : null}
        </div>
      )}
    </Field>
  )
}
