# Project Peach

A household meal planner (the app "Foodie"): it plans the week's dinners from the household's recipes and freezer, and turns the plan into shopping lists the household shops from together, also offline.

## Language

### Offline changes

**Queued change**:
A change a member made on their phone that the server doesn't have yet. It is shown as already made, and sent when there is a signal, also after the app was closed.
_Avoid_: pending op, mutation, offline edit

**Lane**:
A line of queued changes that must reach the server in the order they were made, one at a time. Ticks, Handla klart and plan edits share one lane, because what the server works out from a plan edit depends on what was bought before it.
_Avoid_: queue (for the line itself), scope

**Dropped change**:
A queued change that will never be saved: the server turned it down because the household's data changed meanwhile, or it couldn't be sent. It leaves the queue, and the member is told.
_Avoid_: failed change, lost change, rejected change (rejection is one of the two ways a change is dropped)

### Plans and days

**Plan**:
The household's dinners for a period of days, a draft or the active one.

**Event**:
Something about a day's dinner that the planner follows, such as guests, little time or eating out. It belongs to the household and a date, not to a plan. The interface calls it a condition.
_Avoid_: constraint

**Deciding event**:
An event that decides what a day eats: no dinner, or need leftovers. A day with one changes only through that event.

**Day kind**:
What a planned day is, from its dinner and its events. A day is exactly one of the kinds below, and its kind says what the household can do with it: move its dinner, move another dinner onto it, re-roll it, pick a recipe for it, change its side or its extra servings.

**Cooking day**:
A day that cooks a recipe of its own.

**Empty day**:
A day with no dinner and no deciding event: the planner found no recipe for it, the household emptied it, or its recipe was deleted.

**No-dinner day**:
A day with a no-dinner event: the household eats out or is away.

**Planner leftovers day**:
A day that eats a cooking day's extra servings because the planner, or the cooking day's extra-servings choice, put them there, with no event. Anything can replace it.
_Avoid_: planned leftovers

**Planner freezer day**:
A day that eats ready-made meals the planner chose because no recipe fit it, with no event. Anything can replace it.

**Condition leftovers day**:
A day whose need-leftovers event takes leftovers from another day. It eats what that day cooks, or nothing if that day cooks nothing.

**Condition freezer day**:
A day whose need-leftovers event takes ready-made meals from the freezer.
