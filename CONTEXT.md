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
