import { TriangleAlertIcon, XIcon } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Button } from '@/components/ui/button'
import type { Recipe } from '@/features/recipes/api'
import {
  dismissUnusedBought,
  mayGoStaleLead,
  type UnusedBought,
  type UnusedBoughtItem,
  unusedBoughtItemText,
  unusedBoughtLead,
  useUnusedBought
} from './unused-bought'

/**
 * The warning after a change to the confirmed plan that leaves bought
 * ingredients unused (#81). Shown once, until it's closed.
 */
export function UnusedBoughtAlert({ recipes }: { recipes: Recipe[] }) {
  const warning = useUnusedBought()
  if (!warning) return null
  // Pinned to the bottom of the screen, since the change may be far down the
  // plan, and it stays until it's closed.
  return (
    <div className="fixed inset-x-0 bottom-4 z-40 flex justify-center px-4">
      <UnusedBoughtNotice
        warning={warning}
        recipes={recipes}
        onClose={dismissUnusedBought}
      />
    </div>
  )
}

export function UnusedBoughtNotice({
  warning,
  recipes,
  onClose
}: {
  warning: UnusedBought
  recipes: Recipe[]
  onClose: () => void
}) {
  const { t } = useTranslation()
  const recipeName = (id: string) =>
    recipes.find((recipe) => recipe.id === id)?.name ??
    t('planForms.unusedBought.unknownRecipe')
  const unused = warning.items.length > 0
  const stale = (warning.mayGoStale ?? []).length > 0
  return (
    <div
      role="alert"
      className="flex max-h-[70vh] w-full max-w-xl gap-3 overflow-y-auto rounded-lg border border-amber-300 bg-amber-50 p-4 text-amber-950 text-sm shadow-lg dark:border-amber-800 dark:bg-amber-950 dark:text-amber-100"
    >
      <TriangleAlertIcon className="mt-0.5 size-5 shrink-0 text-amber-600 dark:text-amber-400" />
      <div className="grid flex-1 gap-4">
        {unused ? (
          <section className="grid gap-2">
            <p className="font-medium">
              {t('planForms.unusedBought.unusedTitle')}
            </p>
            <p>{unusedBoughtLead(warning, recipeName)}</p>
            <ItemList items={warning.items} />
            <p className="text-amber-900/80 dark:text-amber-100/80">
              {t('planForms.unusedBought.unusedHint')}
            </p>
          </section>
        ) : null}
        {stale ? (
          <section className="grid gap-2">
            <p className="font-medium">
              {t('planForms.unusedBought.staleTitle')}
            </p>
            <p>{mayGoStaleLead(warning, recipeName)}</p>
            <ItemList items={warning.mayGoStale} />
            <p className="text-amber-900/80 dark:text-amber-100/80">
              {t('planForms.unusedBought.staleHint')}
            </p>
          </section>
        ) : null}
      </div>
      <Button
        variant="ghost"
        size="icon"
        className="-mt-1 -mr-1 shrink-0 hover:bg-amber-100 dark:hover:bg-amber-900"
        aria-label={t('planForms.unusedBought.close')}
        onClick={onClose}
      >
        <XIcon />
      </Button>
    </div>
  )
}

function ItemList({ items }: { items: UnusedBoughtItem[] }) {
  return (
    <ul className="grid list-disc gap-0.5 pl-5">
      {items.map((item) => (
        <li key={item.ingredientId}>{unusedBoughtItemText(item)}</li>
      ))}
    </ul>
  )
}
