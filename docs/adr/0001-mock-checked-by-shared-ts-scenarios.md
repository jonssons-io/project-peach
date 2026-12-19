# The mock is checked against the backend by shared TypeScript scenarios

The mock (`VITE_MOCK_API=true`) is permanent: features are reviewed on localhost against it, so it must behave like the backend, rules and computed fields included. To keep the two from drifting apart, key behaviours are written once as contract scenarios in TypeScript (vitest, `frontend/src/api/contract/`) and run against both adapters: against the mock in the frontend's CI, and against the backend's compose stack in the backend's CI. Every answer from either adapter is also checked against the contract's schemas. Decided 19 Dec 2026 (#310).

## Considered options

- **Data files that don't belong to either language** (YAML request → expected answer, a pytest runner and a vitest runner): rejected because the matching rules would be written twice, in Python and TS, and setting up a household (ingredients, recipes, dinners, a shop) would become long chains of HTTP steps in a home-made scenario language.
- **Python scenarios** (pytest against the backend, and against the mock served over HTTP by a Node process): rejected because mock work would mean writing Python in the backend's test code, on the other side of the backend–frontend working agreement.

## Consequences

- Scenarios use only the API: no database writes and no worker calls, which the backend's integration tests do use. Random planner proposals can't be asserted on, so dinners are placed by hand.
- A scenario that fails against one adapter is drift: first check whether the scenario or the mock is wrong; a real backend difference is an `ask:backend`.
- A mock test that checks the same contract rule as a scenario is deleted, not kept alongside.
