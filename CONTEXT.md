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

**Plan edit**:
A change to what the household's days eat: starting, confirming, discarding or clearing a plan, picking, clearing, swapping or re-rolling a day's dinner, changing its sides or extra servings, eating ready-made boxes, or adding, changing or removing an event. The member names the edit; whether it goes to a plan's day or to a day added by hand follows from the day. Plan edits are sent in the same lane as ticks and Handla klart, and one made offline is sent after a reload.
_Avoid_: mutation, plan change (for an event or a hand-added day too)

**Stale**:
Cached data a change has made out of date. Each kind of change makes a fixed set of data stale (a plan edit: the plans, the planned days, the candidates, the events, the freezer and the shopping lists), and stale data on screen is read again at once.
_Avoid_: dirty, invalidated (the library's word)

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

**No-cooking event**:
An event for a day when the household eats at home but nothing that needs cooking is made. The interface calls it "Bara värma". It isn't a deciding event: it limits what the day can make, and says nothing about where the food comes from.
_Avoid_: reheat day, no-dinner (that is eating out or away)

**Needs cooking**:
A recipe that a day makes itself, main or side, with a cooking time above 0. A recipe with a cooking time of 0 doesn't, nor does a plain ingredient, nor anything eaten as leftovers or from the freezer.

**Day kind**:
What a planned day is, from its dinner and its events. A day is exactly one of the kinds below, and its kind says what the household can do with it: move its dinner, move another dinner onto it, re-roll it, pick a recipe for it, change its sides or its extra servings.

**Day without cooking**:
A day with a no-cooking event. It isn't a day kind of its own: it is any of the kinds below except a no-dinner day, by its dinner and its other events. It is given leftovers first, then ready-made meals, then a main with a cooking time of 0, and is otherwise an empty day. Something it makes that needs cooking anyway, because the household chose it, is flagged on the day.

**Cooking day**:
A day that cooks a recipe of its own, with all its sides.

**Empty day**:
A day with no dinner and no deciding event: the planner found no recipe for it, the household emptied it, or its recipe was deleted.

**No-dinner day**:
A day with a no-dinner event: the household eats out or is away.

**Planner leftovers day**:
A day that eats a cooking day's extra servings because the planner, or the cooking day's extra-servings choice, put them there, with no deciding event. It can cook sides. Anything can replace it.
_Avoid_: planned leftovers

**Planner freezer day**:
A day that eats ready-made meals the planner chose because no recipe fit it, or because nothing is cooked that day, with no deciding event. It can cook sides. Anything can replace it.

**Condition leftovers day**:
A day whose need-leftovers event takes leftovers from another day. It eats what that day cooks, or nothing if that day cooks nothing, and it can cook sides. The day it eats from can be a dinner added by hand outside the plan.

**Condition freezer day**:
A day whose need-leftovers event takes ready-made meals from the freezer. It can cook sides.

**Side made fresh**:
A side that a leftovers day or a freezer day makes itself, at that day's own servings and bought for that day. The day lists it under "Laga" if it needs cooking, and otherwise under "Gör i ordning". On a leftovers day each side is either this or eaten as leftovers ("Rester"), cooked bigger on the cooking day. The side recipe's leftover-friendly tag decides at first, and the household can switch it per day.
_Avoid_: new side, extra side

### The contract and its adapters

**Contract**:
The API as `backend/openapi/peach.yaml` describes it: its operations, shapes, rules and computed fields. It is what both adapters must do.
_Avoid_: API spec, schema (a schema is one part of it)

**Adapter**:
Something that answers the contract's requests. There are two: the backend and the mock.

**Backend**:
The adapter that runs in production, with the database behind it.
_Avoid_: real API, server

**Mock**:
The in-memory adapter the frontend runs with `VITE_MOCK_API=true`, used to review features on localhost. It is permanent and must behave as the contract says, not only answer its types.
_Avoid_: fake, stub, simple mock

**Contract scenario**:
Requests and the answers the contract says they get, written once and run against both adapters, each in a household of its own.
_Avoid_: shared test, conformance test

**Drift**:
A difference between what the mock and the backend answer to the same requests.
