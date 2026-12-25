import { Link } from '@tanstack/react-router'
import { useTranslation } from 'react-i18next'
import type { Ingredient } from '@/features/ingredients/api'
import { type PreferredSide, type Recipe, sideKey } from './api'
import { MainSideIcon } from './RecipeDetails'
import { sideName } from './SidePicker'
import { formatAmount, formatServingCount } from './scale'
import { sideQuantity } from './sides'

/**
 * One of a recipe's two lists of sides (#338), with how much of each goes
 * with the servings being viewed. Shows nothing when the list is empty.
 */
export function SideList({
  id,
  title,
  sides,
  recipe,
  servings,
  ingredients,
  recipes,
  onOpenRecipe
}: {
  /** The heading's id, which names the section. */
  id: string
  title: string
  sides: PreferredSide[]
  /** The main, and the servings of it being viewed. */
  recipe: Recipe
  servings: number
  ingredients: Ingredient[]
  recipes: Recipe[]
  /** Opens a side recipe in place, at the servings that go with the main. */
  onOpenRecipe?: (recipeId: string, servings?: number) => void
}) {
  const { t } = useTranslation()
  if (sides.length === 0) return null

  const amountOf = (side: PreferredSide) => {
    const quantity = sideQuantity(side, recipe, servings)
    // An ingredient from before sides had amounts.
    if (quantity === null) return null
    if (side.kind === 'recipe') {
      return t('recipes.sideServings', {
        servings: formatServingCount(quantity)
      })
    }
    const unit = ingredients.find((i) => i.id === side.ingredientId)?.baseUnit
    return unit ? formatAmount(quantity, unit) : null
  }

  return (
    <section
      aria-labelledby={id}
      className="grid gap-2"
    >
      <h3
        id={id}
        className="font-medium text-muted-foreground text-sm uppercase tracking-wide"
      >
        {title}
      </h3>
      <ul className="divide-y rounded-lg border">
        {sides.map((side) => {
          const name = sideName(side, ingredients, recipes)
          const label = (
            <>
              {name}
              <span className="sr-only">{t('recipes.recipeSuffix')}</span>
            </>
          )
          const linkClass =
            'break-words rounded-sm text-left underline-offset-4 outline-none hover:underline focus-visible:ring-[3px] focus-visible:ring-ring/50'
          return (
            <li
              key={sideKey(side)}
              className="flex items-baseline justify-between gap-4 px-4 py-2.5"
            >
              <span className="flex min-w-0 items-baseline gap-1.5">
                <MainSideIcon
                  always={side.always}
                  className="size-3.5 shrink-0 self-center"
                />
                {side.kind === 'recipe' && name && onOpenRecipe ? (
                  <button
                    type="button"
                    onClick={() =>
                      onOpenRecipe(
                        side.recipeId,
                        sideQuantity(side, recipe, servings) ?? undefined
                      )
                    }
                    className={`${linkClass} cursor-pointer`}
                  >
                    {label}
                  </button>
                ) : side.kind === 'recipe' && name ? (
                  <Link
                    to="/recipes/$recipeId"
                    params={{
                      recipeId: side.recipeId
                    }}
                    className={linkClass}
                  >
                    {label}
                  </Link>
                ) : (
                  <span className={name ? 'break-words' : 'italic'}>
                    {name ??
                      (side.kind === 'recipe'
                        ? t('recipes.unknownRecipe')
                        : t('recipes.unknownIngredient'))}
                  </span>
                )}
              </span>
              <span className="shrink-0 text-right tabular-nums">
                {amountOf(side)}
              </span>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
