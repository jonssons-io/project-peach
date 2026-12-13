import { PlusIcon, XIcon } from 'lucide-react'
import { useId, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { ControlProps } from '@/components/form/Field'
import { Input } from '@/components/ui/input'
import type { Ingredient } from '@/features/ingredients/api'
import { sameName } from '@/features/ingredients/labels'
import { cn } from '@/lib/utils'
import { type PreferredSide, RECIPE_LIMITS, type Recipe, sideKey } from './api'
import { SideIcon } from './RecipeDetails'

const MAX_OPTIONS = 8
const collator = new Intl.Collator('sv')

type Option =
  | {
      kind: 'side'
      side: PreferredSide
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
  side: PreferredSide,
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
  /** Every recipe, to name the picked sides. */
  recipes: Recipe[]
  /** The recipes the picker offers: those usable as a side. */
  sideRecipes: Recipe[]
  value: PreferredSide[]
  onChange: (sides: PreferredSide[]) => void
  onBlur: () => void
  /** Opens the quick-add for an ingredient that isn't in the list yet. */
  onAddNew: (name: string) => void
}

/**
 * Picks any number of sides by typing part of a name: ingredients and side
 * recipes in one list. The picked sides show as chips under the input.
 * When no ingredient has the typed name, the last option adds it as a new
 * ingredient.
 */
export function SidePicker({
  control,
  ingredients,
  recipes,
  sideRecipes,
  value,
  onChange,
  onBlur,
  onAddNew
}: SidePickerProps) {
  const { t } = useTranslation()
  const listId = useId()
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)

  const picked = new Set(value.map(sideKey))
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
      (option) => option.kind === 'side' && !picked.has(sideKey(option.side))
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
  const full = value.length >= RECIPE_LIMITS.sides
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
      onChange([
        ...value,
        option.side
      ])
      setQuery('')
      setActive(0)
    } else {
      setOpen(false)
      onAddNew(option.name)
    }
  }

  const remove = (side: PreferredSide) =>
    onChange(value.filter((other) => sideKey(other) !== sideKey(side)))

  return (
    <div className="grid gap-2">
      <div className="relative">
        <Input
          {...control}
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
            setActive(0)
            setOpen(true)
          }}
          onBlur={() => {
            setOpen(false)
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
            } else if (
              event.key === 'Backspace' &&
              query === '' &&
              value.length > 0
            ) {
              // Backspace in the empty input takes off the last side.
              remove(value[value.length - 1])
            }
          }}
        />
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
                  index === activeIndex && 'bg-accent text-accent-foreground'
                )}
                // Keep focus in the input, so blur doesn't close the list first.
                onMouseDown={(event) => event.preventDefault()}
                onMouseMove={() => setActive(index)}
                onClick={() => choose(option)}
              >
                {option.kind === 'side' ? (
                  <>
                    <span className="flex-1 truncate">{option.name}</span>
                    <span className="text-muted-foreground text-xs">
                      {option.side.kind === 'recipe'
                        ? t('recipes.sidePicker.kindRecipe')
                        : t('recipes.sidePicker.kindIngredient')}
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

      {value.length > 0 ? (
        <ul
          aria-label={t('recipes.sidePicker.pickedLabel')}
          className="flex flex-wrap gap-1.5"
        >
          {value.map((side) => {
            const name = sideName(side, ingredients, recipes)
            return (
              <li
                key={sideKey(side)}
                className="inline-flex items-center gap-1 rounded-full border bg-secondary py-0.5 pr-0.5 pl-2.5 text-secondary-foreground text-sm"
              >
                {side.kind === 'recipe' ? (
                  <SideIcon className="size-3.5 shrink-0" />
                ) : null}
                <span className={name ? undefined : 'italic'}>
                  {name ??
                    (side.kind === 'recipe'
                      ? t('recipes.unknownRecipe')
                      : t('recipes.unknownIngredient'))}
                </span>
                {side.kind === 'recipe' ? (
                  <span className="sr-only">{t('recipes.recipeSuffix')}</span>
                ) : null}
                <button
                  type="button"
                  aria-label={
                    name
                      ? t('recipes.sidePicker.remove', {
                          name
                        })
                      : t('recipes.sidePicker.removeUnnamed')
                  }
                  className="flex size-6 cursor-pointer items-center justify-center rounded-full text-muted-foreground outline-none hover:bg-accent hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50"
                  onClick={() => remove(side)}
                >
                  <XIcon className="size-3.5" />
                </button>
              </li>
            )
          })}
        </ul>
      ) : null}
    </div>
  )
}
