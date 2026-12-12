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
