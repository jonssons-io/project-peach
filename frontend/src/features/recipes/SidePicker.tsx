import { CheckIcon, PlusIcon } from 'lucide-react'
import { useId, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { ControlProps } from '@/components/form/Field'
import { Input } from '@/components/ui/input'
import type { Ingredient } from '@/features/ingredients/api'
import { sameName } from '@/features/ingredients/labels'
import { cn } from '@/lib/utils'
import { RECIPE_LIMITS, type Recipe, type SideRef, sideKey } from './api'

const MAX_OPTIONS = 8
const collator = new Intl.Collator('sv')

type Option =
  | {
      kind: 'side'
      side: SideRef
      name: string
    }
  | {
      kind: 'add'
      name: string
    }

/**
 * A side's name, from the ingredient or recipe it points to, or undefined
 * when that no longer exists.
 */
export function sideName(
  side: SideRef,
  ingredients: Ingredient[],
  recipes: Recipe[]
): string | undefined {
  return side.kind === 'ingredient'
    ? ingredients.find((i) => i.id === side.ingredientId)?.name
    : recipes.find((r) => r.id === side.recipeId)?.name
}

type SidePickerProps = {
  /** From the surrounding `Field`, so the input is labelled and described. */
  control: ControlProps
  ingredients: Ingredient[]
  /** The recipes the picker offers: those usable as a side. */
  sideRecipes: Recipe[]
  /** The sides already in this list: shown with a check, so it's clear. */
  picked: SideRef[]
  /** The sides in the recipe's other list, which aren't offered here. */
  pickedElsewhere: SideRef[]
  onPick: (side: SideRef) => void
  /** Opens the quick-add for an ingredient that isn't in the list yet. */
  onAddNew: (name: string) => void
}

/**
 * Picks sides one at a time by typing part of a name: ingredients and side
 * recipes in one list. The form shows the picked ones under it (#338), and
 * the open list, which covers them, marks them with a check (#356).
 * When no ingredient has the typed name, the last option adds it as a new
 * ingredient.
 */
export function SidePicker({
  control,
  ingredients,
  sideRecipes,
  picked,
  pickedElsewhere,
  onPick,
  onAddNew
}: SidePickerProps) {
  const { t } = useTranslation()
  const listId = useId()
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const inputRef = useRef<HTMLInputElement>(null)
  // The name of the side just added, read out to screen readers. The search
  // is kept meanwhile, so the side stays in view with its check.
  const [added, setAdded] = useState('')

  const pickedKeys = new Set(picked.map(sideKey))
  const taken = new Set(pickedElsewhere.map(sideKey))
  const isPicked = (option: Option) =>
    option.kind === 'side' && pickedKeys.has(sideKey(option.side))
  const search = query.trim().toLocaleLowerCase('sv')
  const candidates: Option[] = [
    ...ingredients.map((ingredient) => ({
      kind: 'side' as const,
      side: {
        kind: 'ingredient' as const,
        ingredientId: ingredient.id
      },
      name: ingredient.name
    })),
    ...sideRecipes.map((recipe) => ({
      kind: 'side' as const,
      side: {
        kind: 'recipe' as const,
        recipeId: recipe.id
      },
      name: recipe.name
    }))
  ]
  const matches = candidates
    .filter(
      (option) => option.kind === 'side' && !taken.has(sideKey(option.side))
    )
    .filter((option) => option.name.toLocaleLowerCase('sv').includes(search))
    .sort((a, b) => {
      // Names that start with the search come first.
      if (search) {
        const aStarts = a.name.toLocaleLowerCase('sv').startsWith(search)
        const bStarts = b.name.toLocaleLowerCase('sv').startsWith(search)
        if (aStarts !== bStarts) return aStarts ? -1 : 1
      }
      return collator.compare(a.name, b.name)
    })
    .slice(0, MAX_OPTIONS)
  const exact = ingredients.some((i) => sameName(i.name, query))
  // The contract's cap: with that many sides, one must go first.
  const full = picked.length + pickedElsewhere.length >= RECIPE_LIMITS.sides
  const options: Option[] = full
    ? []
    : [
        ...matches,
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
    if (option.kind === 'side') {
      // Already added; it's removed in the list under the field.
      if (isPicked(option)) return
      onPick(option.side)
      setAdded(option.name)
      // Typing the next name replaces this search.
      inputRef.current?.select()
    } else {
      setOpen(false)
      onAddNew(option.name)
    }
  }

  return (
    <div className="relative">
      <Input
        {...control}
        ref={inputRef}
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={open}
        aria-controls={listId}
        aria-activedescendant={open ? optionId(activeIndex) : undefined}
        autoComplete="off"
        placeholder={
          full
            ? t('recipes.sidePicker.placeholderFull', {
                max: RECIPE_LIMITS.sides
              })
            : t('recipes.sidePicker.placeholder')
        }
        value={query}
        onFocus={() => setOpen(true)}
        onClick={() => setOpen(true)}
        onChange={(event) => {
          setQuery(event.target.value)
          setAdded('')
          setActive(0)
          setOpen(true)
        }}
        onBlur={() => {
          setOpen(false)
          if (added) setQuery('')
          setAdded('')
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
          } else if (event.key === 'Enter') {
            // Enter picks the option instead of submitting the form.
            event.preventDefault()
            const option = open ? options[activeIndex] : undefined
            if (option) choose(option)
            else setOpen(true)
          } else if (event.key === 'Escape' && open) {
            event.preventDefault()
            event.stopPropagation()
            setOpen(false)
          }
        }}
      />
      <span
        role="status"
        className="sr-only"
      >
        {added
          ? t('recipes.sidePicker.addedNamed', {
              name: added
            })
          : null}
      </span>
      {open && options.length > 0 ? (
        <div
          id={listId}
          role="listbox"
          aria-label={t('recipes.sidePicker.listLabel')}
          className="absolute top-full right-0 left-0 z-50 mt-1 max-h-72 overflow-y-auto rounded-md border bg-popover p-1 text-popover-foreground shadow-md"
        >
          {options.map((option, index) => (
            // biome-ignore lint/a11y/useKeyWithClickEvents: the keyboard stays in the input, which picks the active option (aria-activedescendant).
            <div
              key={option.kind === 'side' ? sideKey(option.side) : 'add'}
              id={optionId(index)}
              role="option"
              aria-selected={index === activeIndex}
              tabIndex={-1}
              className={cn(
                'flex cursor-pointer items-center gap-2 rounded-sm px-2 py-1.5 text-sm',
                index === activeIndex && 'bg-accent text-accent-foreground',
                isPicked(option) &&
                  'cursor-default bg-emerald-500/10 font-medium'
              )}
              // Keep focus in the input, so blur doesn't close the list first.
              onMouseDown={(event) => event.preventDefault()}
              onMouseMove={() => setActive(index)}
              onClick={() => choose(option)}
            >
              {option.kind === 'side' ? (
                <>
                  <span className="flex-1 truncate">{option.name}</span>
                  {isPicked(option) ? (
                    <span className="flex items-center gap-1 text-emerald-700 text-xs dark:text-emerald-400">
                      <CheckIcon className="size-4" />
                      {t('recipes.sidePicker.added')}
                    </span>
                  ) : (
                    <span className="text-muted-foreground text-xs">
                      {option.side.kind === 'recipe'
                        ? t('recipes.sidePicker.kindRecipe')
                        : t('recipes.sidePicker.kindIngredient')}
                    </span>
                  )}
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
