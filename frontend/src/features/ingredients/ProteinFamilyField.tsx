import type { AnyFieldApi } from '@tanstack/react-form'
import { PencilIcon, PlusIcon } from 'lucide-react'
import { useId, useState } from 'react'
import { isConflict } from '@/api/problem'
import { Field, fieldError, RequiredMark } from '@/components/form/Field'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'
import type { ProteinFamily, ProteinFamilyInput } from './api'
import { duplicateFamilyMessage, sameName } from './labels'

/** Emojis to tap when creating a family, with what screen readers say. */
export const FAMILY_EMOJIS: {
  emoji: string
  label: string
}[] = [
  {
    emoji: '🐷',
    label: 'Gris'
  },
  {
    emoji: '🐮',
    label: 'Ko'
  },
  {
    emoji: '🐔',
    label: 'Kyckling'
  },
  {
    emoji: '🦃',
    label: 'Kalkon'
  },
  {
    emoji: '🦆',
    label: 'Anka'
  },
  {
    emoji: '🐑',
    label: 'Lamm'
  },
  {
    emoji: '🦌',
    label: 'Vilt'
  },
  {
    emoji: '🐟',
    label: 'Fisk'
  },
  {
    emoji: '🦐',
    label: 'Skaldjur'
  },
  {
    emoji: '🥚',
    label: 'Ägg'
  },
  {
    emoji: '🧀',
    label: 'Ost'
  },
  {
    emoji: '🫘',
    label: 'Bönor'
  },
  {
    emoji: '🌱',
    label: 'Vegetariskt'
  }
]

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
        label="Proteinfamilj"
        required
        assistiveText="T.ex. Fläsk för bacon och fläskfilé"
        info="Planeringen sprider ut middagar ur samma familj, och familjens emoji visas i kalendern."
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
                Välj familj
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
                    aria-label={`Redigera ${selected.name}`}
                    title={`Redigera ${selected.name}`}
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
                  Ny familj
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
      ? 'Fyll i ett namn på familjen.'
      : trimmed.length > 50
        ? 'Korta namnet till högst 50 tecken.'
        : existing && family
          ? `Det finns redan en familj som heter ${existing.name}. Välj ett annat namn.`
          : undefined
    const nextEmojiError = isSingleEmoji(emoji)
      ? undefined
      : 'Välj en emoji, eller skriv in en egen.'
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
          : family
            ? 'Det gick inte att spara familjen. Försök igen.'
            : 'Det gick inte att lägga till familjen. Försök igen.'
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
        {family ? `Redigera ${family.name}` : 'Ny familj'}
      </legend>

      <Field
        label="Namn på familjen"
        required
        error={nameError}
      >
        {(control) => (
          <Input
            {...control}
            autoComplete="off"
            placeholder="t.ex. Fläsk"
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
          Emoji
          <RequiredMark />
        </legend>
        <div className="flex flex-wrap gap-1.5">
          {FAMILY_EMOJIS.map((option) => (
            <button
              key={option.emoji}
              type="button"
              aria-label={option.label}
              aria-pressed={emoji === option.emoji}
              title={option.label}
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
            aria-label="Egen emoji"
            autoComplete="off"
            placeholder="Egen"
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
          {emojiError ?? 'Visas för familjens middagar i planen och kalendern'}
        </p>
      </fieldset>

      {family ? (
        <p className="text-muted-foreground text-xs">
          Ändringen gäller alla ingredienser i familjen.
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
            Avbryt
          </Button>
        ) : null}
        <Button
          variant="outline"
          disabled={pending}
          onClick={() => void save()}
        >
          {pending
            ? family
              ? 'Sparar…'
              : 'Lägger till…'
            : family
              ? 'Spara familj'
              : 'Lägg till familj'}
        </Button>
      </div>
    </fieldset>
  )
}
