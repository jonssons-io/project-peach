import { TriangleAlertIcon } from 'lucide-react'
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import {
  type UnusedIngredient,
  unusedIngredientText
} from '@/features/recipes/usage'
import { cn } from '@/lib/utils'
import type { Ingredient, ProteinFamily } from './api'
import { FreshIcon, FrozenIcon, ProteinIcon, ThawIcon } from './icons'
import {
  freezerLabel,
  freezerShort,
  frozenTitle,
  thawPhrase,
  thawShort,
  thawTitle
} from './labels'

/**
 * An ingredient's protein, fresh and freezer details in its list row, after a
 * warning when no recipe uses it (#384). From
 * `sm` up, icons with short text (the family's emoji and name for a protein,
 * a leaf for fresh, a snowflake for the freezer mode, a clock for thawing),
 * pushed to the right of the name. On phones,
 * where there's no hover to explain an icon, the same facts as labelled
 * chips on their own line under the name.
 */
export function IngredientDetails({
  ingredient,
  unused,
  family
}: {
  ingredient: Ingredient
  /** Why the ingredient is never planned; undefined when it can be. */
  unused?: UnusedIngredient
  /** The ingredient's protein family, when it's a protein. */
  family?: ProteinFamily
}) {
  const { t } = useTranslation()
  const protein = ingredient.isProtein
  const proteinTitle = family
    ? t('ingredients.details.proteinTitle', {
        family: family.name
      })
    : t('ingredients.details.protein')
  const frozen = ingredient.canBeFrozen
  const thaw = frozen ? thawShort(ingredient.thawDaysAhead) : undefined
  const thawText = frozen ? thawPhrase(ingredient.thawDaysAhead) : undefined

  const unusedShort = unused
    ? unused.sides.length > 0
      ? t('recipes.unused.ingredientInSidesShort')
      : t('recipes.unused.ingredientShort')
    : undefined

  if (!protein && !ingredient.fresh && !frozen && !unused) return null

  return (
    <>
      <span className="hidden items-center gap-4 text-muted-foreground text-sm sm:ml-auto sm:flex">
        {unused ? (
          <span className="text-amber-700 dark:text-amber-300">
            <IconText
              icon={<TriangleAlertIcon />}
              title={unusedIngredientText(unused)}
            >
              {unusedShort}
            </IconText>
          </span>
        ) : null}
        {protein ? (
          <IconText
            icon={family ? <span>{family.emoji}</span> : <ProteinIcon />}
            title={proteinTitle}
          >
            {family?.name ?? t('ingredients.details.protein')}
          </IconText>
        ) : null}
        {ingredient.fresh ? (
          <IconText
            icon={<FreshIcon />}
            title={t('ingredients.details.fresh')}
          />
        ) : null}
        {frozen ? (
          <IconText
            icon={<FrozenIcon />}
            title={frozenTitle(ingredient.freezerMode)}
          >
            {freezerShort(ingredient.freezerMode)}
          </IconText>
        ) : null}
        {thaw ? (
          <IconText
            icon={<ThawIcon />}
            title={thawTitle(ingredient.thawDaysAhead) ?? ''}
          >
            {thaw}
          </IconText>
        ) : null}
      </span>

      <span className="flex flex-wrap gap-1.5 sm:hidden">
        {unused ? (
          <Chip className="bg-amber-500/15 text-amber-900 dark:text-amber-200">
            <TriangleAlertIcon aria-hidden />
            {unusedShort}
          </Chip>
        ) : null}
        {protein ? (
          <Chip className="bg-rose-500/10 text-rose-800 dark:text-rose-300">
            {family ? (
              <span aria-hidden>{family.emoji}</span>
            ) : (
              <ProteinIcon className="text-current" />
            )}
            {family
              ? t('ingredients.details.proteinChip', {
                  family: family.name
                })
              : t('ingredients.details.protein')}
          </Chip>
        ) : null}
        {ingredient.fresh ? (
          <Chip className="bg-green-500/10 text-green-800 dark:text-green-300">
            <FreshIcon className="text-current" />
            {t('ingredients.details.fresh')}
          </Chip>
        ) : null}
        {frozen ? (
          <Chip className="bg-sky-500/10 text-sky-800 dark:text-sky-300">
            <FrozenIcon className="text-current" />
            {[
              freezerLabel(ingredient.freezerMode),
              thawText
            ]
              .filter(Boolean)
              .join(' · ')}
          </Chip>
        ) : null}
      </span>
    </>
  )
}

/**
 * An icon with optional short text. `title` gives the hover tooltip and,
 * when there's no text, what screen readers hear.
 */
function IconText({
  icon,
  title,
  children
}: {
  icon: ReactNode
  title: string
  children?: ReactNode
}) {
  return (
    <span
      title={title}
      className="flex items-center gap-1 [&_svg]:size-4 [&_svg]:shrink-0"
    >
      <span aria-hidden>{icon}</span>
      <span className="sr-only">{title}</span>
      {children ? <span aria-hidden>{children}</span> : null}
    </span>
  )
}

function Chip({
  className,
  children
}: {
  className: string
  children: ReactNode
}) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs [&_svg]:size-3',
        className
      )}
    >
      {children}
    </span>
  )
}
