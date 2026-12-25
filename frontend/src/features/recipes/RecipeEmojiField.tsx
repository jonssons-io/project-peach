import type { AnyFieldApi } from '@tanstack/react-form'
import { ChevronDownIcon } from 'lucide-react'
import { useId, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { fieldError } from '@/components/form/Field'
import { Input } from '@/components/ui/input'
import { lastGrapheme } from '@/features/ingredients/ProteinFamilyField'
import { cn } from '@/lib/utils'

/**
 * Dish emojis to tap. `dish` picks what screen readers say:
 * `recipes.emojiField.dishes.<dish>`.
 */
export const DISH_EMOJIS = [
  {
    emoji: '🍝',
    dish: 'pasta'
  },
  {
    emoji: '🍕',
    dish: 'pizza'
  },
  {
    emoji: '🌮',
    dish: 'taco'
  },
  {
    emoji: '🌯',
    dish: 'wrap'
  },
  {
    emoji: '🍔',
    dish: 'burger'
  },
  {
    emoji: '🍲',
    dish: 'stew'
  },
  {
    emoji: '🥘',
    dish: 'pan'
  },
  {
    emoji: '🍛',
    dish: 'curry'
  },
  {
    emoji: '🍜',
    dish: 'noodleSoup'
  },
  {
    emoji: '🍣',
    dish: 'sushi'
  },
  {
    emoji: '🦞',
    dish: 'crayfish'
  },
  {
    emoji: '🥗',
    dish: 'salad'
  },
  {
    emoji: '🥧',
    dish: 'pie'
  },
  {
    emoji: '🍳',
    dish: 'fryingPan'
  }
] as const

const optionClass =
  'flex size-9 cursor-pointer items-center justify-center rounded-md border text-xl outline-none transition-colors hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50'
const selectedClass = 'border-primary bg-accent ring-1 ring-primary'

type RecipeEmojiFieldProps = {
  /** A TanStack Form field whose value is one emoji, or '' for the default. */
  field: AnyFieldApi
  /** The emoji used when there's no override: the main family's, or a plate. */
  defaultEmoji: string
  /** Where the default comes from, e.g. "Fläsk", for its label. */
  defaultLabel: string
}

/**
 * The recipe's emoji: its main protein family's by default, or one picked
 * from the dish suggestions or typed. In a narrow pane the suggestions are
 * folded away behind a button that shows the current emoji (#356).
 */
export function RecipeEmojiField({
  field,
  defaultEmoji,
  defaultLabel
}: RecipeEmojiFieldProps) {
  const { t } = useTranslation()
  const id = useId()
  const value: string = field.state.value
  const suggested = DISH_EMOJIS.some((s) => s.emoji === value)
  const error = fieldError(field)
  const [open, setOpen] = useState(false)
  const toggleRef = useRef<HTMLButtonElement>(null)
  const pick = (emoji: string) => {
    field.handleChange(emoji)
    field.handleBlur()
    setOpen(false)
    // Only shown in a narrow pane, where the tapped emoji folds away.
    if (toggleRef.current?.offsetParent) toggleRef.current.focus()
  }

  return (
    <fieldset
      aria-describedby={`${id}-description`}
      className="@container relative grid gap-1.5"
    >
      <legend className="mb-1.5 font-medium text-sm">
        {t('recipes.emojiField.legend')}
      </legend>
      <button
        ref={toggleRef}
        type="button"
        aria-expanded={open}
        aria-controls={`${id}-options`}
        aria-label={t('recipes.emojiField.change', {
          emoji: value || defaultEmoji
        })}
        onClick={() => setOpen((wasOpen) => !wasOpen)}
        className={cn(
          optionClass,
          '@md:hidden w-auto justify-start gap-2 justify-self-start border-input px-3'
        )}
      >
        <span aria-hidden>{value || defaultEmoji}</span>
        <span className="text-sm">
          {value
            ? t('recipes.emojiField.changeShort')
            : t('recipes.emojiField.default')}
        </span>
        <ChevronDownIcon
          className={cn('size-4 text-muted-foreground', open && 'rotate-180')}
        />
      </button>
      <div
        id={`${id}-options`}
        className={cn('flex flex-wrap gap-1.5', !open && '@max-md:hidden')}
      >
        <button
          type="button"
          aria-pressed={value === ''}
          aria-label={t('recipes.emojiField.defaultLabel', {
            label: defaultLabel
          })}
          title={t('recipes.emojiField.defaultLabel', {
            label: defaultLabel
          })}
          onClick={() => pick('')}
          className={cn(
            optionClass,
            'w-auto gap-1.5 px-2.5',
            value === '' ? selectedClass : 'border-input'
          )}
        >
          <span aria-hidden>{defaultEmoji}</span>
          <span
            aria-hidden
            className="text-sm"
          >
            {t('recipes.emojiField.default')}
          </span>
        </button>
        {DISH_EMOJIS.map((option) => (
          <button
            key={option.emoji}
            type="button"
            aria-label={t(`recipes.emojiField.dishes.${option.dish}`)}
            aria-pressed={value === option.emoji}
            title={t(`recipes.emojiField.dishes.${option.dish}`)}
            onClick={() => pick(option.emoji)}
            className={cn(
              optionClass,
              value === option.emoji ? selectedClass : 'border-input'
            )}
          >
            <span aria-hidden>{option.emoji}</span>
          </button>
        ))}
        <Input
          aria-label={t('recipes.emojiField.custom')}
          autoComplete="off"
          placeholder={t('recipes.emojiField.customPlaceholder')}
          value={suggested ? '' : value}
          onChange={(event) =>
            field.handleChange(lastGrapheme(event.target.value))
          }
          onBlur={field.handleBlur}
          aria-invalid={error ? true : undefined}
          className={cn(
            'h-9 w-20 text-center text-xl placeholder:text-sm',
            value && !suggested && selectedClass
          )}
        />
      </div>
      <p
        id={`${id}-description`}
        className={cn(
          'text-xs',
          error ? 'text-destructive' : 'text-muted-foreground'
        )}
      >
        {error ?? t('recipes.emojiField.description')}
      </p>
    </fieldset>
  )
}
