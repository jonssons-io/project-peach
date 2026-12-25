# Frontend rules

## Drawers and dialogs

- A form for adding or editing something that isn't inline opens in a **drawer**: `DrawerShell` in `src/components/drawer`.
- The exception is a record shown in a **detail pane** beside its list, like a recipe: it's edited in place in that pane, and a new one opens there as an empty form (see `features/recipes`).
- A **dialog** is only for things that need the user's attention or confirmation, such as a destructive action. Use `ConfirmDialog` in `src/components/dialog` (added in #45) or `Dialog` in `src/components/ui`.

## Forms

Build every form input from the field components in `src/components/form` (`NumberField`, `SelectField`, `CheckboxField`, or `Field` for a new kind of control). A field is laid out as:

```
label* (i)
control
assistive text, or the validation error
```

- A required field gets a red `*` right after its label, with no space.
- A field in a row of a list (a recipe's ingredients and sides) uses `inRow`: the input looks as usual, but its label is only read out, and an error gets its own line under the row. The list's heading or the control's placeholder must say what the value is.
- A unit (`min`, `%`, `st`) goes inside the input, after the value, in the muted text colour.

### Where help text goes

- **Assistive text** is what you need to fill in the field correctly: what it means, an example, the format. It's always visible and one short line. Don't repeat the label.
- **Tooltip (`info`, the info icon next to the label)** is background you can skip: how the app uses the value, edge cases, a longer example. Never put anything needed to fill in the field there, because it's hidden and awkward to open on a phone. If it would only repeat the assistive text, leave it out.
- **Section description**: anything true for every field in a section goes there once, not on each field.
- **Validation error**: it replaces the assistive text, so the message must say on its own how to fix the value.

## Dates: today is the starting point

What happened in the app before today doesn't matter when talking to the user (decided 12 Dec 2026, #85).

- Texts about a plan or period count from **today**, not from the plan's first day. A plan for all of 2026 is described from today on (`fromToday` in `features/plan/dates.ts`).
- Days before today can't be edited.
- A calendar opens on the **current month**, with past dates dimmed.

## Interface text: translation keys

No interface text is hard-coded (#5). Every text the user can see or hear (JSX text, `aria-label`, `title`, `placeholder`, `alt`, validation messages, toasts, confirm dialogs, label helpers) comes from a key in `src/locales/sv.json`, through i18next. Swedish is the default and only locale so far; another locale is one new JSON file with the same keys.

- **In a component:** `const { t } = useTranslation()` from `react-i18next`, then `t('freezer.mealDrawer.titleAdd')`. Every component function that shows text calls the hook itself.
- **Outside components** (label helpers, validators, option lists): `import { t } from '@/lib/i18n'`. Never call `t` at module top level: a constant holding text becomes a function (`UNKNOWN_RECIPE` → `unknownRecipe()`), or holds a key that is translated where it's shown.
- **Keys** are nested `feature.screenOrGroup.thing`, camelCase, named for what the text is for, not its wording (`mealDrawer.titleEdit`, not `redigeraFardigRatt`). Texts shared by several features are under `common` (`common.save`, `common.cancel`, `common.loading`, `common.retry`…). Keys are type-checked: a key that isn't in `sv.json` fails `tsc`.
- **Values** go in with `{{name}}`: `"mergedFrom": "Sammanslagen från {{name}}"`. A whole sentence is one key; don't glue sentences together from translated fragments, because word order differs between languages. Lower-casing or joining names the user typed stays in code.
- **Plurals** use i18next's `count`: keys `servings_one` and `servings_other`, called as `t('freezer.servings', { count })`. Don't write `count === 1 ? … : …` in code. Use `{{count, number}}` where the number should be formatted for the locale ("1 500"), plain `{{count}}` otherwise.
- **Text with markup inside** (a link or bold word in the middle of a sentence) uses `<Trans i18nKey="…" components={{ … }} />`.
- **Not translated:** what users typed (names, notes: stored and shown exactly as typed), mock and demo data (`api/demo-data.ts`, the `mock-api.ts` files; it stands in for the backend), units that are data (`g`, `ml`), messages for developers (`throw new Error`, console), and Clerk's own screens (they use `@clerk/localizations`).
- **Sorting and comparing names** stays Swedish (`Intl.Collator('sv')`, `toLocaleLowerCase('sv')`): that's a product rule (Decisions), not interface text.

### Tests assert on keys

Tests run without a locale (`src/test/setup.ts`), so `t` returns the key instead of Swedish text, followed by its values as JSON if it has any. Build the expected string with `tk` from `@/test/tk`, which is type-checked like `t`:

```ts
screen.getByRole('button', { name: tk('common.save') })
expect(formatServings(4)).toBe(tk('freezer.servings', { count: 4 })) // 'freezer.servings {"count":4}'
```

Never assert on Swedish interface text. Names in test data ("Köttfärssås") are data and stay as they are.
