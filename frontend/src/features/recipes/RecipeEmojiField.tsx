import type { AnyFieldApi } from '@tanstack/react-form'
import { useId } from 'react'
import { fieldError } from '@/components/form/Field'
import { Input } from '@/components/ui/input'
import { lastGrapheme } from '@/features/ingredients/ProteinFamilyField'
import { cn } from '@/lib/utils'

/** Dish emojis to tap, with what screen readers say. */
export const DISH_EMOJIS: {
  emoji: string
  label: string
}[] = [
  {
    emoji: '🍝',
    label: 'Pasta'
  },
  {
    emoji: '🍕',
    label: 'Pizza'
  },
  {
    emoji: '🌮',
    label: 'Taco'
  },
  {
    emoji: '🌯',
    label: 'Wrap'
  },
  {
    emoji: '🍔',
    label: 'Hamburgare'
  },
  {
    emoji: '🍲',
    label: 'Gryta'
  },
  {
    emoji: '🥘',
    label: 'Panna'
  },
  {
    emoji: '🍛',
    label: 'Curry'
  },
  {
    emoji: '🍜',
    label: 'Nudelsoppa'
  },
  {
    emoji: '🍣',
    label: 'Sushi'
  },
  {
    emoji: '🦞',
    label: 'Kräftor'
  },
  {
    emoji: '🥗',
    label: 'Sallad'
  },
  {
    emoji: '🥧',
    label: 'Paj'
  },
  {
    emoji: '🍳',
    label: 'Stekpanna'
  }
]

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
 * from the dish suggestions or typed.
 */
export function RecipeEmojiField({
  field,
  defaultEmoji,
  defaultLabel
}: RecipeEmojiFieldProps) {
  const id = useId()
  const value: string = field.state.value
  const suggested = DISH_EMOJIS.some((s) => s.emoji === value)
  const error = fieldError(field)
  const pick = (emoji: string) => {
    field.handleChange(emoji)
    field.handleBlur()
  }

  return (
    <fieldset
      aria-describedby={`${id}-description`}
      className="grid gap-1.5"
    >
      <legend className="mb-1.5 font-medium text-sm">Emoji</legend>
      <div className="flex flex-wrap gap-1.5">
        <button
          type="button"
          aria-pressed={value === ''}
          aria-label={`Standard: ${defaultLabel}`}
          title={`Standard: ${defaultLabel}`}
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
            Standard
          </span>
        </button>
        {DISH_EMOJIS.map((option) => (
          <button
            key={option.emoji}
            type="button"
            aria-label={option.label}
            aria-pressed={value === option.emoji}
            title={option.label}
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
          aria-label="Egen emoji"
          autoComplete="off"
          placeholder="Egen"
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
        {error ?? 'Visas för receptet i listan, planen och kalendern'}
      </p>
    </fieldset>
  )
}
