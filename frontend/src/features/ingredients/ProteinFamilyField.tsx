import type { AnyFieldApi } from '@tanstack/react-form'
import { PencilIcon, PlusIcon } from 'lucide-react'
import { useId, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { offlineSaveMessage } from '@/api/offline'
import { isConflict } from '@/api/problem'
import { Field, fieldError, RequiredMark } from '@/components/form/Field'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import type { ProteinFamily, ProteinFamilyInput } from './api'
import { duplicateFamilyMessage, sameName } from './labels'

/**
 * Emojis to tap when creating a family. `name` picks what screen readers
 * say: the key `ingredients.family.emojis.<name>`.
 */
export const FAMILY_EMOJIS = [
  {
    emoji: '🐷',
    name: 'pig'
  },
  {
    emoji: '🐮',
    name: 'cow'
  },
  {
    emoji: '🐔',
    name: 'chicken'
  },
  {
    emoji: '🦃',
    name: 'turkey'
  },
  {
    emoji: '🦆',
    name: 'duck'
  },
  {
    emoji: '🐑',
    name: 'lamb'
  },
  {
    emoji: '🦌',
    name: 'game'
  },
  {
    emoji: '🐟',
    name: 'fish'
  },
  {
    emoji: '🦐',
    name: 'shellfish'
  },
  {
    emoji: '🥚',
    name: 'egg'
  },
  {
    emoji: '🧀',
    name: 'cheese'
  },
  {
    emoji: '🫘',
    name: 'beans'
  },
  {
    emoji: '🌱',
    name: 'vegetarian'
  }
] as const

const segmenter = new Intl.Segmenter('sv', {
  granularity: 'grapheme'
})

function graphemes(value: string): string[] {
  return Array.from(segmenter.segment(value.trim()), (s) => s.segment)
}

/**
 * The last character typed, so typing a new emoji into the box replaces the
 * old one instead of adding to it.
 */
export function lastGrapheme(value: string): string {
  return graphemes(value).at(-1) ?? ''
}

/** True for exactly one emoji, including ones joined from several (🧑‍🍳). */
export function isSingleEmoji(value: string): boolean {
  const parts = graphemes(value)
  return parts.length === 1 && /\p{Extended_Pictographic}/u.test(parts[0])
}

export function familyLabel(family: ProteinFamily): string {
  return `${family.emoji} ${family.name}`
}

const collator = new Intl.Collator('sv')

/** What the inline editor is doing: adding a family, or editing one. */
type Editing =
  | {
      mode: 'new'
    }
  | {
      mode: 'edit'
      family: ProteinFamily
    }

type ProteinFamilyFieldProps = {
  /** A TanStack Form field whose value is a protein family id. */
  field: AnyFieldApi
  families: ProteinFamily[]
  /** Creates the family, or updates it when an id is given. */
  onSaveFamily: (
    input: ProteinFamilyInput,
    id?: string
  ) => Promise<ProteinFamily>
}

/**
 * Picks a protein family. A new one can be added inline, and the picked one
 * renamed or given another emoji, without leaving the ingredient form.
 */
export function ProteinFamilyField({
  field,
  families,
  onSaveFamily
}: ProteinFamilyFieldProps) {
  const { t } = useTranslation()
  // Families saved here, shown even before the parent's list refetches.
  const [saved, setSaved] = useState<ProteinFamily[]>([])
  const options = [
    ...families.map((f) => saved.find((s) => s.id === f.id) ?? f),
    ...saved.filter((s) => !families.some((f) => f.id === s.id))
  ].sort((a, b) => collator.compare(a.name, b.name))
  const [editing, setEditing] = useState<Editing | undefined>(
    families.length === 0
      ? {
          mode: 'new'
        }
      : undefined
  )
  const selected = options.find((f) => f.id === field.state.value)

  const select = (id: string) => {
    field.handleChange(id)
    setEditing(undefined)
  }

  return (
    <div className="grid gap-3">
      <Field
        label={t('ingredients.family.label')}
        required
        assistiveText={t('ingredients.family.assistiveText')}
        info={t('ingredients.family.info')}
        error={fieldError(field)}
      >
        {(control) => (
          <div className="flex gap-2">
            <select
              {...control}
              name={field.name}
              className="h-9 w-full min-w-0 cursor-pointer rounded-md border border-input bg-transparent px-3 text-base shadow-xs outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-invalid:border-destructive md:text-sm dark:bg-input/30"
              value={field.state.value}
              onBlur={field.handleBlur}
              onChange={(event) => select(event.target.value)}
            >
              <option
                value=""
                disabled
              >
                {t('ingredients.family.placeholder')}
              </option>
              {options.map((family) => (
                <option
                  key={family.id}
                  value={family.id}
                >
                  {familyLabel(family)}
                </option>
              ))}
            </select>
            {editing ? null : (
              <>
                {selected ? (
                  <Button
                    variant="outline"
                    size="icon"
                    aria-label={t('ingredients.family.edit', {
                      name: selected.name
                    })}
                    title={t('ingredients.family.edit', {
                      name: selected.name
                    })}
                    onClick={() =>
                      setEditing({
                        mode: 'edit',
                        family: selected
                      })
                    }
                  >
                    <PencilIcon />
                  </Button>
                ) : null}
                <Button
                  variant="outline"
                  onClick={() =>
                    setEditing({
                      mode: 'new'
                    })
                  }
                >
                  <PlusIcon />
                  {t('ingredients.family.new')}
                </Button>
              </>
            )}
          </div>
        )}
      </Field>

      {editing ? (
        <FamilyEditor
          // A fresh editor for each family, so its fields start over.
          key={editing.mode === 'edit' ? editing.family.id : 'new'}
          family={editing.mode === 'edit' ? editing.family : undefined}
          families={options}
          canCancel={options.length > 0}
          onCancel={() => setEditing(undefined)}
          onPickExisting={select}
          onSave={async (input) => {
            const family = await onSaveFamily(
              input,
              editing.mode === 'edit' ? editing.family.id : undefined
            )
            setSaved((list) => [
              ...list.filter((s) => s.id !== family.id),
              family
            ])
            select(family.id)
          }}
        />
      ) : null}
    </div>
  )
}

type FamilyEditorProps = {
  /** The family to edit. Leave out to add a new one. */
  family?: ProteinFamily
  families: ProteinFamily[]
  canCancel: boolean
  onCancel: () => void
  /** Called instead of adding a duplicate of a family that exists. */
  onPickExisting: (id: string) => void
  onSave: (input: ProteinFamilyInput) => Promise<void>
}

/** The inline name and emoji fields for adding or editing a family. */
function FamilyEditor({
  family,
  families,
  canCancel,
  onCancel,
  onPickExisting,
  onSave
}: FamilyEditorProps) {
  const { t } = useTranslation()
  const id = useId()
  const [name, setName] = useState(family?.name ?? '')
  const [emoji, setEmoji] = useState(family?.emoji ?? '')
  const [nameError, setNameError] = useState<string>()
  const [emojiError, setEmojiError] = useState<string>()
  const [saveError, setSaveError] = useState<string>()
  const [pending, setPending] = useState(false)
  const suggested = FAMILY_EMOJIS.some((s) => s.emoji === emoji)

  const save = async () => {
    const trimmed = name.trim()
    const existing = families.find(
      (f) => f.id !== family?.id && sameName(f.name, trimmed)
    )
    const nextNameError = !trimmed
      ? t('ingredients.family.nameRequired')
      : trimmed.length > 50
        ? t('ingredients.family.nameTooLong')
        : existing && family
          ? duplicateFamilyMessage(existing.name, true)
          : undefined
    const nextEmojiError = isSingleEmoji(emoji)
      ? undefined
      : t('ingredients.family.emojiRequired')
    setNameError(nextNameError)
    setEmojiError(nextEmojiError)
    setSaveError(undefined)
    if (nextNameError || nextEmojiError) return
    if (existing && !family) {
      // Already there: just pick it.
      onPickExisting(existing.id)
      return
    }
    setPending(true)
    try {
      await onSave({
        name: trimmed,
        emoji: emoji.trim()
      })
    } catch (error) {
      setSaveError(
        isConflict(error)
          ? duplicateFamilyMessage(trimmed, Boolean(family))
          : (offlineSaveMessage(error) ??
              (family
                ? t('ingredients.family.saveFailed')
                : t('ingredients.family.addFailed')))
      )
      setPending(false)
    }
  }

  // Enter saves the family instead of submitting the ingredient form.
  const saveOnEnter = (event: React.KeyboardEvent) => {
    if (event.key === 'Enter') {
      event.preventDefault()
      void save()
    }
  }

  return (
    <fieldset className="grid gap-4 rounded-md border border-dashed p-3">
      <legend className="px-1 font-medium text-sm">
        {family
          ? t('ingredients.family.edit', {
              name: family.name
            })
          : t('ingredients.family.new')}
      </legend>

      <Field
        label={t('ingredients.family.nameLabel')}
        required
        error={nameError}
      >
        {(control) => (
          <Input
            {...control}
            autoComplete="off"
            placeholder={t('ingredients.family.namePlaceholder')}
            value={name}
            onChange={(event) => {
              setName(event.target.value)
              setNameError(undefined)
            }}
            onKeyDown={saveOnEnter}
          />
        )}
      </Field>

      <fieldset
        aria-describedby={`${id}-emoji-description`}
        className="grid gap-1.5"
      >
        <legend className="mb-1.5 font-medium text-sm">
          {t('ingredients.family.emojiLabel')}
          <RequiredMark />
        </legend>
        <div className="flex flex-wrap gap-1.5">
          {FAMILY_EMOJIS.map((option) => (
            <button
              key={option.emoji}
              type="button"
              aria-label={t(`ingredients.family.emojis.${option.name}`)}
              aria-pressed={emoji === option.emoji}
              title={t(`ingredients.family.emojis.${option.name}`)}
              onClick={() => {
                setEmoji(option.emoji)
                setEmojiError(undefined)
              }}
              className={cn(
                'flex size-9 cursor-pointer items-center justify-center rounded-md border text-xl outline-none transition-colors hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50',
                emoji === option.emoji
                  ? 'border-primary bg-accent ring-1 ring-primary'
                  : 'border-input'
              )}
            >
              <span aria-hidden>{option.emoji}</span>
            </button>
          ))}
          <Input
            aria-label={t('ingredients.family.customEmojiLabel')}
            autoComplete="off"
            placeholder={t('ingredients.family.customEmojiPlaceholder')}
            value={suggested ? '' : emoji}
            onChange={(event) => {
              setEmoji(lastGrapheme(event.target.value))
              setEmojiError(undefined)
            }}
            onKeyDown={saveOnEnter}
            aria-invalid={emojiError ? true : undefined}
            className={cn(
              'h-9 w-20 text-center text-xl placeholder:text-sm',
              emoji && !suggested && 'border-primary ring-1 ring-primary'
            )}
          />
        </div>
        <p
          id={`${id}-emoji-description`}
          className={cn(
            'text-xs',
            emojiError ? 'text-destructive' : 'text-muted-foreground'
          )}
        >
          {emojiError ?? t('ingredients.family.emojiDescription')}
        </p>
      </fieldset>

      {family ? (
        <p className="text-muted-foreground text-xs">
          {t('ingredients.family.editNote')}
        </p>
      ) : null}
      {saveError ? (
        <p
          role="alert"
          className="text-destructive text-xs"
        >
          {saveError}
        </p>
      ) : null}

      <div className="flex justify-end gap-2">
        {canCancel ? (
          <Button
            variant="ghost"
            onClick={onCancel}
          >
            {t('common.cancel')}
          </Button>
        ) : null}
        <Button
          variant="outline"
          disabled={pending}
          onClick={() => void save()}
        >
          {pending
            ? family
              ? t('common.saving')
              : t('ingredients.family.adding')
            : family
              ? t('ingredients.family.save')
              : t('ingredients.family.add')}
        </Button>
      </div>
    </fieldset>
  )
}
