import app from './parts/app.json'
import freezer from './parts/freezer.json'
import ingredients from './parts/ingredients.json'
import plan from './parts/plan.json'
import planForms from './parts/planForms.json'
import planWeeks from './parts/planWeeks.json'
import recipes from './parts/recipes.json'
import shopping from './parts/shopping.json'
import sv from './sv.json'

/**
 * The Swedish texts, the default locale. Another locale is one more JSON
 * file with the same keys, added to `resources` in `src/lib/i18n.ts`.
 *
 * TEMPORARY (#5): the parts are merged into sv.json before the PR.
 */
export const svTranslation = {
  ...sv,
  ...app,
  ...freezer,
  ...ingredients,
  ...plan,
  ...planForms,
  ...planWeeks,
  ...recipes,
  ...shopping
}
