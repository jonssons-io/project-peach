import { PlusIcon } from 'lucide-react'
import { useId, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { ControlProps } from '@/components/form/Field'
import { Input } from '@/components/ui/input'
import type { Ingredient } from '@/features/ingredients/api'
import { sameName, unitShort } from '@/features/ingredients/labels'
import { cn } from '@/lib/utils'

const MAX_OPTIONS = 8
const collator = new Intl.Collator('sv')

type Option =
  | {
      kind: 'ingredient'
      ingredient: Ingredient
    }
  | {
      kind: 'add'
      name: string
    }

type IngredientPickerProps = {
  /** From the surrounding `Field`, so the input is labelled and described. */
  control: ControlProps
  ingredients: Ingredient[]
  /** Ingredients on the recipe's other lines, left out of the options. */
  usedIds: string[]
  /** The picked ingredient's id, or '' for none. */
  value: string
  onChange: (ingredientId: string) => void
  onBlur: () => void
  /** Opens the quick-add for an ingredient that isn't in the list yet. */
  onAddNew: (name: string) => void
}

/**
 * Picks an ingredient by typing part of its name. When nothing matches,
 * the last option adds the typed name as a new ingredient.
 */
export function IngredientPicker({
  control,
  ingredients,
  usedIds,
  value,
  onChange,
  onBlur,
  onAddNew
}: IngredientPickerProps) {
  const { t } = useTranslation()
  const listId = useId()
  const selected = ingredients.find((i) => i.id === value)
  const [query, setQuery] = useState(selected?.name ?? '')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)

  // Show the name of an ingredient picked from outside, e.g. a quick-add.
  const [shownId, setShownId] = useState(value)
  if (value !== shownId && (selected || value === '')) {
    setShownId(value)
    setQuery(selected?.name ?? '')
  }

  const search = query.trim().toLocaleLowerCase('sv')
  const typing = search !== '' && !(selected && sameName(selected.name, query))
  const matches = ingredients
    .filter((i) => i.id === value || !usedIds.includes(i.id))
    .filter((i) => !typing || i.name.toLocaleLowerCase('sv').includes(search))
    .sort((a, b) => {
      // Names that start with the search come first.
      if (typing) {
        const aStarts = a.name.toLocaleLowerCase('sv').startsWith(search)
        const bStarts = b.name.toLocaleLowerCase('sv').startsWith(search)
        if (aStarts !== bStarts) return aStarts ? -1 : 1
      }
      return collator.compare(a.name, b.name)
    })
    .slice(0, MAX_OPTIONS)
  const exact = ingredients.some((i) => sameName(i.name, query))
  const options: Option[] = [
    ...matches.map((ingredient) => ({
      kind: 'ingredient' as const,
      ingredient
    })),
    ...(exact
      ? []
      : [
          {
            kind: 'add' as const,
            name: query.trim()
          }
        ])
  ]
  const activeIndex = Math.min(active, options.length - 1)
  const optionId = (index: number) => `${listId}-${index}`

  const choose = (option: Option) => {
    setOpen(false)
    if (option.kind === 'ingredient') {
      onChange(option.ingredient.id)
      setShownId(option.ingredient.id)
      setQuery(option.ingredient.name)
    } else {
      onAddNew(option.name)
    }
  }

  return (
    <div className="relative">
      <Input
        {...control}
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={open}
        aria-controls={listId}
        aria-activedescendant={open ? optionId(activeIndex) : undefined}
        autoComplete="off"
        // Plain text in the row until it's focused or has an error.
        className="text-ellipsis border-transparent bg-transparent px-2 shadow-none dark:bg-transparent"
        placeholder={t('recipes.ingredientPicker.placeholder')}
        value={query}
        onFocus={() => setOpen(true)}
        onClick={() => setOpen(true)}
        onChange={(event) => {
          setQuery(event.target.value)
          setActive(0)
          setOpen(true)
          // Typing a name that isn't the picked one unpicks it.
          if (selected && !sameName(selected.name, event.target.value)) {
            onChange('')
            setShownId('')
          }
        }}
        onBlur={() => {
          setOpen(false)
          // A typed name that matches an ingredient exactly picks it.
          const match = ingredients.find(
            (i) => sameName(i.name, query) && !usedIds.includes(i.id)
          )
          if (match && match.id !== value) {
            onChange(match.id)
            setShownId(match.id)
            setQuery(match.name)
          }
          onBlur()
        }}
        onKeyDown={(event) => {
          if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
            event.preventDefault()
            setOpen(true)
            const step = event.key === 'ArrowDown' ? 1 : -1
            setActive(
              (activeIndex + step + options.length) %
                Math.max(options.length, 1)
            )
          } else if (event.key === 'Enter' && open) {
            // Enter picks the option instead of submitting the form.
            event.preventDefault()
            const option = options[activeIndex]
            if (option) choose(option)
          } else if (event.key === 'Escape' && open) {
            event.preventDefault()
            event.stopPropagation()
            setOpen(false)
          }
        }}
      />
      {open && options.length > 0 ? (
        <div
          id={listId}
          role="listbox"
          aria-label={t('recipes.ingredientPicker.listLabel')}
          className="absolute top-full right-0 left-0 z-50 mt-1 max-h-72 overflow-y-auto rounded-md border bg-popover p-1 text-popover-foreground shadow-md"
        >
          {options.map((option, index) => (
            // biome-ignore lint/a11y/useKeyWithClickEvents: the keyboard stays in the input, which picks the active option (aria-activedescendant).
            <div
              key={option.kind === 'ingredient' ? option.ingredient.id : 'add'}
              id={optionId(index)}
              role="option"
              aria-selected={index === activeIndex}
              tabIndex={-1}
              className={cn(
                'flex cursor-pointer items-center gap-2 rounded-sm px-2 py-1.5 text-sm',
                index === activeIndex && 'bg-accent text-accent-foreground'
              )}
              // Keep focus in the input, so blur doesn't close the list first.
              onMouseDown={(event) => event.preventDefault()}
              onMouseMove={() => setActive(index)}
              onClick={() => choose(option)}
            >
              {option.kind === 'ingredient' ? (
                <>
                  <span className="flex-1 truncate">
                    {option.ingredient.name}
                  </span>
                  <span className="text-muted-foreground text-xs">
                    {unitShort(option.ingredient.baseUnit)}
                  </span>
                </>
              ) : (
                <>
                  <PlusIcon className="size-4 text-muted-foreground" />
                  <span className="truncate">
                    {option.name
                      ? t('recipes.newIngredientOption.named', {
                          name: option.name
                        })
                      : t('recipes.newIngredientOption.unnamed')}
                  </span>
                </>
              )}
            </div>
          ))}
        </div>
      ) : null}
    </div>
  )
}
