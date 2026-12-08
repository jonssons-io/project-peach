import { Repeat2Icon, SaladIcon } from 'lucide-react'
import type { ComponentProps, ReactNode } from 'react'
import type { Ingredient, ProteinFamily } from '@/features/ingredients/api'
import { FrozenIcon } from '@/features/ingredients/icons'
import { cn } from '@/lib/utils'
import type { Recipe } from './api'

export const LEFTOVER_TEXT = 'text-amber-700 dark:text-amber-400'

/** Leftover friendly: an amber "again" arrow, beside the freezer snowflake. */
export function LeftoverIcon({
  className,
  ...props
}: ComponentProps<typeof Repeat2Icon>) {
  return (
    <Repeat2Icon
      aria-hidden
      className={cn(LEFTOVER_TEXT, className)}
      {...props}
    />
  )
}

export const SIDE_TEXT = 'text-violet-700 dark:text-violet-400'

/** A side recipe: a violet salad bowl (#53). */
export function SideIcon({
  className,
  ...props
}: ComponentProps<typeof SaladIcon>) {
  return (
    <SaladIcon
      aria-hidden
      className={cn(SIDE_TEXT, className)}
      {...props}
    />
  )
}

/**
 * The protein families of a recipe's protein ingredients, in line order,
 * each once. TODO(#51): show only the main protein's family once a recipe
 * marks one.
 */
export function recipeFamilies(
  recipe: Recipe,
  ingredients: Ingredient[],
  families: ProteinFamily[]
): ProteinFamily[] {
  const found: ProteinFamily[] = []
  for (const line of recipe.lines) {
    const ingredient = ingredients.find((i) => i.id === line.ingredientId)
    if (!ingredient?.isProtein) continue
    const family = families.find((f) => f.id === ingredient.proteinFamilyId)
    if (family && !found.includes(family)) found.push(family)
  }
  return found
}

/**
 * A recipe's leftover, freezer and side tags as icons, meant to sit just right of
 * the recipe's name. The icon boxes stretch to the row's height with the
 * icon centred. `title` gives the hover text; screen readers get it too.
 */
export function RecipeTagIcons({
  recipe,
  large = false,
  className
}: {
  recipe: Recipe
  /** 20px icons, beside a page heading; 16px by default. */
  large?: boolean
  className?: string
}) {
  if (!recipe.leftoverFriendly && !recipe.freezable && !recipe.isSide) {
    return null
  }
  return (
    <span
      className={cn(
        'flex shrink-0 items-stretch gap-2',
        large ? '[&_svg]:size-5' : '[&_svg]:size-4',
        className
      )}
    >
      {recipe.leftoverFriendly ? (
        <Icon
          icon={<LeftoverIcon />}
          title="Restvänlig"
        />
      ) : null}
      {recipe.freezable ? (
        <Icon
          icon={<FrozenIcon />}
          title="Går att frysa"
        />
      ) : null}
      {recipe.isSide ? (
        <Icon
          icon={<SideIcon />}
          title="Tillbehör"
        />
      ) : null}
    </span>
  )
}

/**
 * A recipe's protein families (from `recipeFamilies`). From `sm` up, each
 * family's emoji and name; on phones, chips.
 *
 * Alignment: every item stretches to the height of the tallest one in its
 * row, and its emoji box fills that height with the emoji centred.
 */
export function RecipeFamilies({
  families,
  className
}: {
  families: ProteinFamily[]
  className?: string
}) {
  if (families.length === 0) return null

  return (
    <>
      <span
        className={cn(
          'hidden items-stretch gap-4 text-muted-foreground text-sm sm:flex',
          className
        )}
      >
        {families.map((family) => (
          <span
            key={family.id}
            className="flex items-stretch gap-1.5"
          >
            <Emoji>{family.emoji}</Emoji>
            <span className="flex items-center">
              <span className="sr-only">Protein: </span>
              {family.name}
            </span>
          </span>
        ))}
      </span>

      <span className="flex flex-wrap items-stretch gap-1.5 sm:hidden">
        {families.map((family) => (
          <span
            key={family.id}
            className="inline-flex items-stretch gap-1 rounded-full bg-rose-500/10 px-2 py-0.5 text-rose-800 text-xs dark:text-rose-300"
          >
            <Emoji small>{family.emoji}</Emoji>
            <span className="flex items-center">
              <span className="sr-only">Protein: </span>
              {family.name}
            </span>
          </span>
        ))}
      </span>
    </>
  )
}

/**
 * The emoji that stands for a recipe in a list: its first protein family's,
 * or a plate when it has no protein. A box as tall as its row, emoji centred.
 * TODO(#51): the main protein's family, and the recipe's own emoji override.
 */
export function RecipeEmoji({ families }: { families: ProteinFamily[] }) {
  return (
    <span
      aria-hidden
      className="flex w-7 shrink-0 items-center justify-center text-2xl leading-none"
    >
      {families[0]?.emoji ?? '🍽️'}
    </span>
  )
}

/** An icon whose meaning is the hover tooltip and the screen reader text. */
function Icon({ icon, title }: { icon: ReactNode; title: string }) {
  return (
    <span
      title={title}
      className="flex items-center [&_svg]:shrink-0"
    >
      {icon}
      <span className="sr-only">{title}</span>
    </span>
  )
}

/**
 * An emoji drawn like an icon: a box as wide as the line icons (16px, or
 * 12px when `small`) and as tall as its row, with the emoji centred in it.
 * An emoji is a text glyph, so at text size it's taller than the letters
 * beside it and its bottom lines up with theirs, which reads as sitting on
 * the baseline. Sized down to the icon box and with no line height, it
 * centres like the icons do.
 */
function Emoji({
  small = false,
  children
}: {
  small?: boolean
  children: ReactNode
}) {
  return (
    <span
      aria-hidden
      className={cn(
        'flex shrink-0 items-center justify-center leading-none',
        small ? 'w-3 text-[10px]' : 'w-4 text-[13px]'
      )}
    >
      {children}
    </span>
  )
}
