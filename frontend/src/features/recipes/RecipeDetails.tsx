import { HeartIcon, PlusIcon, Repeat2Icon, SaladIcon } from 'lucide-react'
import type { ComponentProps, ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { FrozenIcon } from '@/features/ingredients/icons'
import { cn } from '@/lib/utils'
import type { Recipe } from './api'
import type { RecipeProtein } from './protein'
import { TagChip } from './SpecialTagsField'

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

/** A favourite: a filled heart (#327). */
export function FavouriteIcon({
  className,
  ...props
}: ComponentProps<typeof HeartIcon>) {
  return (
    <HeartIcon
      aria-hidden
      className={cn('fill-current text-rose-600 dark:text-rose-400', className)}
      {...props}
    />
  )
}

export const SIDE_TEXT = 'text-violet-700 dark:text-violet-400'

/** A side: a violet salad bowl (#53). */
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
 * A side in one of a main's two lists (#338): a dimmed plus for one that's
 * always served, the salad bowl for a varied one.
 */
export function MainSideIcon({
  always,
  className
}: {
  always: boolean
  className?: string
}) {
  return always ? (
    <PlusIcon
      aria-hidden
      className={cn('text-muted-foreground/70', className)}
    />
  ) : (
    <SideIcon className={className} />
  )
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
  const { t } = useTranslation()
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
          title={t('recipes.tags.leftoverFriendly')}
        />
      ) : null}
      {recipe.freezable ? (
        <Icon
          icon={<FrozenIcon />}
          title={t('recipes.tags.freezable')}
        />
      ) : null}
      {recipe.isSide ? (
        <Icon
          icon={<SideIcon />}
          title={t('recipes.tags.side')}
        />
      ) : null}
    </span>
  )
}

/**
 * A recipe's main protein and its family (from `recipeProtein`), e.g.
 * "🐷 Bacon · Fläsk". From `sm` up, as text; on phones, a chip.
 *
 * Alignment: every item stretches to the height of the tallest one in its
 * row, and its emoji box fills that height with the emoji centred.
 */
export function RecipeProteinInfo({
  protein,
  className
}: {
  protein: RecipeProtein | undefined
  className?: string
}) {
  const { t } = useTranslation()
  if (!protein) return null
  const text = protein
    ? [
        protein.ingredient.name,
        protein.family?.name
      ]
        .filter(Boolean)
        .join(' · ')
    : undefined

  return (
    <span
      className={cn(
        'flex flex-wrap items-stretch gap-x-4 gap-y-1.5',
        className
      )}
    >
      {protein ? (
        <>
          <span className="hidden items-stretch gap-1.5 text-muted-foreground text-sm sm:flex">
            {protein.family ? <Emoji>{protein.family.emoji}</Emoji> : null}
            <span className="flex items-center">
              <span className="sr-only">{t('recipes.proteinPrefix')}</span>
              {text}
            </span>
          </span>
          <span className="inline-flex items-stretch gap-1 rounded-full bg-rose-500/10 px-2 py-0.5 text-rose-800 text-xs sm:hidden dark:text-rose-300">
            {protein.family ? (
              <Emoji small>{protein.family.emoji}</Emoji>
            ) : null}
            <span className="flex items-center">
              <span className="sr-only">{t('recipes.proteinPrefix')}</span>
              {text}
            </span>
          </span>
        </>
      ) : null}
    </span>
  )
}

/**
 * A recipe's special tags as small chips on one line, meant to sit just
 * right of the recipe's name; nothing when it has none.
 */
export function SpecialTagChips({
  tags,
  className
}: {
  tags: string[]
  className?: string
}) {
  const { t } = useTranslation()
  if (tags.length === 0) return null
  return (
    <span className={cn('flex shrink-0 items-center gap-1.5', className)}>
      <span className="sr-only">{t('recipes.tagsPrefix')}</span>
      {tags.map((tag) => (
        <TagChip
          key={tag}
          small
        >
          {tag}
        </TagChip>
      ))}
    </span>
  )
}

/**
 * The emoji that stands for a recipe in a list (from `recipeEmoji`). A box
 * as tall as its row, emoji centred.
 */
export function RecipeEmoji({ emoji }: { emoji: string }) {
  return (
    <span
      aria-hidden
      className="flex w-7 shrink-0 items-center justify-center text-2xl leading-none"
    >
      {emoji}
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
